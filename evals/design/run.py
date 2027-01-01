"""Check the designs that the real model makes from wishes. It costs money, so CI does not run it.

In server/, after `az login`, with ARCHMORPH_MODEL_ENDPOINT set:
uv run python ../evals/design/run.py [--exam] [case ...]
"""

import argparse
import json
import logging
import os
import re
import sys
import time
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from math import ceil
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx import Response

from archmorph.catalog import catalog

HERE = Path(__file__).resolve().parent
KNOWN = {
    service.terraform_type for item in catalog.capabilities for service in item.services.values()
}
KNOWN |= {
    kind for item in catalog.capabilities for s in item.services.values() for kind in s.other_types
}
KNOWN |= {kind for product in catalog.products for kind in product.terraform_types}
KNOWN |= {own.terraform_type for own in catalog.own_types}
RETRIES = 3
RETRY_DELAY = 20
EXISTING = {"archmorph_external", "archmorph_on_premises"}
PROBLEM_TYPES = (
    "missing part",
    "forbidden part",
    "too large",
    "not linked",
    "no questions",
    "other",
)
ANY_NODE = "*"


def rubric_errors(cases: dict[str, Any]) -> list[str]:
    errors = []
    for name, case in cases.items():
        for i, step in enumerate((case, *case.get("changes", []))):
            label = f"{name}: change-{i:02}" if i else name
            direct = step.get("direct", {})
            embedded = step.get("embedded", {})
            if i and direct:
                errors.append(f"{label}: direct alternatives apply to base requirements only")
            if i and embedded:
                errors.append(f"{label}: embedded alternatives apply to base requirements only")
            if direct.keys() - step["needs"].keys():
                errors.append(f"{label}: direct alternative without a corresponding need")
            if embedded.keys() - step["needs"].keys():
                errors.append(f"{label}: embedded alternative without a corresponding need")
            pairs = [pair for pair in direct.values() if isinstance(pair, list) and len(pair) == 2]
            if len(pairs) != len(direct):
                errors.append(
                    f"{label}: direct alternatives must list source and destination type groups"
                )
            options = [*step["needs"].values(), *(group for pair in pairs for group in pair)]
            if any(not group for group in options):
                errors.append(f"{label}: a requirement has no eligible types")
            embedded_types = {
                kind for alternatives in embedded.values() for kind in alternatives
            } - {ANY_NODE}
            unknown = (
                set(step.get("avoid", []))
                | {k for group in options for k in group}
                | embedded_types
            ) - KNOWN
            if unknown:
                errors.append(f"{label}: unknown types: {sorted(unknown)}")
            for alternatives in embedded.values():
                for pattern in alternatives.values():
                    try:
                        if not pattern:
                            raise ValueError
                        re.compile(pattern)
                    except re.error, TypeError, ValueError:
                        errors.append(f"{label}: invalid embedded evidence pattern")
            if step.keys() & {"most", "smallest"}:
                parts = step.get("smallest")
                if not isinstance(parts, list) or any(
                    not isinstance(p, str) or not p.strip() for p in parts
                ):
                    errors.append(f"{label}: smallest must list the parts of a credible design")
                elif step.get("most") != len(parts) + max(2, ceil(0.3 * len(parts))):
                    errors.append(
                        f"{label}: most must be smallest plus rounded-up 30% slack (at least two)"
                    )
    return errors


def has_embedded_evidence(nodes: list[dict[str, Any]], alternatives: dict[str, str]) -> bool:
    """Check affirmative node evidence; a wildcard rubric must identify the function in its pattern."""
    for node in nodes:
        pattern = alternatives.get(node["kind"], alternatives.get(ANY_NODE))
        if not pattern:
            continue
        reason = (node.get("evidence") or {}).get("source")
        if not isinstance(reason, str):
            continue
        for clause in re.split(r"[.!?;]\s+|\n+", reason):
            # "Deploys without rebuilding via a role" still affirms the role.
            clause = re.sub(
                r"\bwithout\s+\w+ing\b(?:\s+(?!(?:via|through|using|with|by)\b)\w+){0,4}"
                r"(?=\s+(?:via|through|using|with|by)\b)",
                "",
                clause,
                flags=re.I,
            )
            for match in re.finditer(pattern, clause, re.I):
                if re.search(
                    r"\b(?:no|not|never|without|if|unless|optional|consider|could|might)\b",
                    clause[: match.end()],
                    re.I,
                ):
                    continue
                if re.match(
                    r"\s*,?\s*(?:only\s+)?(?:if|unless|when(?:ever)?\s+(?:available|possible|needed)|where\s+(?:available|possible))\b",
                    clause[match.end() :],
                    re.I,
                ):
                    continue
                # "Uses a key without granting delete access" still affirms use of the key.
                return True
    return False


def check(
    case: dict[str, Any],
    design: dict[str, Any],
    *,
    after_change: bool = False,
    strict: bool = False,
) -> list[str]:
    """What is wrong with a design. It says nothing about taste."""
    by_id = {node["id"]: node["kind"] for node in design["nodes"]}
    kinds = set(by_id.values())
    linked = {end for link in design["connections"] for end in (link["source"], link["target"])}
    transfers = {
        (by_id.get(link["source"]), by_id.get(link["target"]))
        for link in design["connections"]
        if link["kind"] == "sends_to"
    }
    direct = {
        what
        for what, (sources, destinations) in case.get("direct", {}).items()
        if transfers.intersection((src, dst) for src in sources for dst in destinations)
    }
    embedded = case.get("embedded", {})
    problems = [
        f"no {what}"
        for what, any_of in case["needs"].items()
        if what not in direct
        and not kinds.intersection(any_of)
        and not (what in embedded and has_embedded_evidence(design["nodes"], embedded[what]))
    ]
    problems += [f"has {kind}" for kind in case.get("avoid", []) if kind in kinds]
    engines = [s["value"] for n in design["nodes"] for s in n.get("settings") or []]
    if case.get("engine") and case["engine"] not in " ".join(map(str, engines)):
        problems.append(f"the database is not {case['engine']}, but {engines}")
    if len(design["nodes"]) > 1:
        problems += [f"not linked: {n['name']}" for n in design["nodes"] if n["id"] not in linked]
    limit = case.get("most", 28)
    if strict:
        parts = len(design["nodes"])
        unit = "parts"
    else:
        parts = sum(n["kind"] not in EXISTING for n in design["nodes"])
        unit = "built parts"
        if case.get("platform") is True:
            limit = 22 if after_change else 20
    if parts > limit:
        problems.append(f"{parts} {unit}")
    if "region" in case:
        needed = {kind for any_of in case["needs"].values() for kind in any_of}
        needed |= {kind for alternatives in embedded.values() for kind in alternatives}
        problems += [
            f"{n['name']} is in {n.get('region')}, not in {case['region']}"
            for n in design["nodes"]
            if n["kind"] != "archmorph_external"
            and (n["kind"] in needed or n.get("region"))
            and n.get("region") != case["region"]
        ]
    if not case.get("questions_optional") and not design["design"]["questions"]:
        problems.append("no questions")
    if "script" in case and not re.search(case["script"], design["design"]["summary"]):
        problems.append("answered in another language")
    return problems


def lost(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """The parts and links that a change removed or replaced, although nobody asked for it."""
    now = {node["id"]: node["kind"] for node in after["nodes"]}
    links = {(k["source"], k["target"], k["kind"]) for k in after["connections"]}
    gone = [f"lost part: {n['name']}" for n in before["nodes"] if now.get(n["id"]) != n["kind"]]
    cut = [k for k in before["connections"] if (k["source"], k["target"], k["kind"]) not in links]
    # One link may move, such as when something is put between two parts.
    return gone + ([f"lost links: {[k['id'] for k in cut]}"] if len(cut) > 1 else [])


def is_busy(response: Response) -> bool:
    """The app says when to try again only if the model is busy. Another 503 is a bad answer."""
    return response.status_code == 429 or (
        response.status_code == 503 and "Retry-After" in response.headers
    )


def post_design(client: TestClient, body: dict[str, Any], label: str) -> Response:
    response = client.post("/api/design", json=body)
    for retry in range(1, RETRIES + 1):
        if not is_busy(response):
            break
        print(
            f"BUSY {label}: HTTP {response.status_code}; retry {retry}/{RETRIES} in {RETRY_DELAY}s"
        )
        time.sleep(RETRY_DELAY)
        response = client.post("/api/design", json=body)
    return response


def live_client() -> TestClient:
    from archmorph.app import create_app

    return TestClient(create_app())


def measure(cases: dict[str, Any], names: list[str], *, exam: bool) -> list[dict[str, Any]]:
    client = live_client()
    saved: list[dict[str, Any]] = []
    for name in names or cases:
        case = cases[name]
        text, design = case["text"], None
        blocked = False
        for i, step in enumerate((None, *case.get("changes", []))):
            label = name
            if step:
                label += f": change-{i:02}" if exam else f": {step['change']}"
            if blocked:
                print(f"NOT MEASURED {label}: previous step did not return a design")
                saved.append(
                    {
                        "case": label,
                        "status": "not measured",
                        "problems": [],
                        "strict_problems": [],
                        "design": None,
                        "reason": "previous step did not return a design",
                    }
                )
                continue
            body: dict[str, Any] = {"text": text}
            if step and design:
                graph = {key: design[key] for key in ("nodes", "connections")}
                body |= {"change": step["change"], "current": graph, "notes": design["design"]}
                text += f"\n\nChanged later: {step['change']}"
            started = time.monotonic()
            response = post_design(client, body, label)
            seconds = time.monotonic() - started
            if is_busy(response):
                error = f"HTTP {response.status_code} after {RETRIES} retries"
                print(f"NOT MEASURED {label} {seconds:.0f}s: {error}")
                saved.append(
                    {
                        "case": label,
                        "status": "not measured",
                        "problems": [],
                        "strict_problems": [],
                        "design": None,
                        "reason": error,
                    }
                )
                blocked = True
                continue
            if response.status_code != 200:
                print(f"FAIL {label} {seconds:.0f}s\n     {response.text[:300]}")
                error = f"HTTP {response.status_code}"
                saved.append(
                    {"case": label, "problems": [error], "strict_problems": [error], "design": None}
                )
                blocked = True
                continue
            answer = response.json()
            avoid = list(dict.fromkeys([*case.get("avoid", []), *((step or {}).get("avoid", []))]))
            overrides = {
                key: step[key] for key in ("most", "questions_optional") if step and key in step
            }
            rubric = case | overrides | {"avoid": avoid}
            problems = check(rubric, answer, after_change=bool(i))
            strict_problems = check(rubric, answer, strict=True)
            if step and design:
                old = {node["id"] for node in design["nodes"]}
                new = [node for node in answer["nodes"] if node["id"] not in old]
                change_problems = [
                    f"no new part for {what}, only {sorted(n['kind'] for n in new)}"
                    for what, any_of in step["needs"].items()
                    if not {n["kind"] for n in new} & set(any_of)
                ]
                change_problems += lost(design, answer)
                problems += change_problems
                strict_problems += change_problems
            design = answer
            by_hand = " ".join(
                filter(None, (case.get("check_by_hand"), (step or {}).get("check_by_hand")))
            )
            saved.append(
                {
                    "case": label,
                    "problems": problems,
                    "strict_problems": strict_problems,
                    "by_hand": by_hand,
                    "design": answer,
                }
            )
            result = "FAIL" if problems else "ok  "
            print(f"{result} {label} {seconds:.0f}s {len(answer['nodes'])} parts")
            for problem in dict.fromkeys(problems):
                print(f"     {problem}")
            if by_hand:
                print(f"     check by hand: {by_hand}")
    return saved


def problem_type(problem: str) -> str:
    if problem == "no questions":
        return "no questions"
    if problem.startswith(("no ", "lost part: ")):
        return "missing part"
    if problem.startswith("has "):
        return "forbidden part"
    if re.fullmatch(r"\d+ (?:built )?parts", problem):
        return "too large"
    if problem.startswith("not linked: "):
        return "not linked"
    return "other"


def report(saved: list[dict[str, Any]], *, aggregate: bool) -> int:
    measured = [row for row in saved if row.get("status") != "not measured"]
    not_measured = len(saved) - len(measured)
    for key, rules in (
        ("problems", "with the owner's rules"),
        ("strict_problems", "with the examiner's stricter size limits"),
    ):
        passed = sum(not row[key] for row in measured)
        print(
            f"{rules}: {passed} passed, {len(measured) - passed} failed, {not_measured} not measured"
        )
        if aggregate:
            counts = Counter(problem_type(p) for row in measured for p in row[key])
            print("  " + ", ".join(f"{kind}: {counts[kind]}" for kind in PROBLEM_TYPES))
    return int(bool(not_measured or any(row["problems"] for row in measured)))


def main() -> int:
    parser = argparse.ArgumentParser(description="Check designs from the live model.")
    parser.add_argument("--exam", action="store_true", help="use the held-out exam")
    parser.add_argument(
        "--aggregate", action="store_true", help="print only totals for the full held-out exam"
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="validate the selected rubric offline; do not call the app",
    )
    parser.add_argument("--save", type=Path, help="write private designs and checks to this file")
    parser.add_argument("names", nargs="*", metavar="case", help="case names (default: all)")
    args = parser.parse_args()
    if args.aggregate and (not args.exam or args.names):
        parser.error("--aggregate requires --exam and does not take case names")
    source = "exam.json" if args.exam else "wishes.json"
    try:
        cases = json.loads((HERE / source).read_text(encoding="utf-8"))
        errors = rubric_errors(cases)
    except OSError, ValueError, TypeError, KeyError, AttributeError:
        if not args.aggregate:
            raise
        parser.error("could not read or validate the held-out rubric")
    if not cases:
        parser.error(f"{source} has no cases")
    unknown = set(args.names) - cases.keys()
    if unknown:
        parser.error(f"unknown cases in {source}: {', '.join(sorted(unknown))}")
    if errors:
        parser.error("the held-out rubric is invalid" if args.aggregate else "\n".join(errors))
    if args.validate:
        print(
            f"{source}: {len(cases)} requests and {sum(len(c.get('changes', [])) for c in cases.values())} changes validated offline"
        )
        return 0

    try:
        if args.aggregate:
            # Suppress in-process app output as well as our own progress and failure details.
            previous = logging.root.manager.disable
            logging.disable(sys.maxsize)
            try:
                with open(os.devnull, "w") as quiet, redirect_stdout(quiet), redirect_stderr(quiet):
                    saved = measure(cases, args.names, exam=True)
            finally:
                logging.disable(previous)
        else:
            saved = measure(cases, args.names, exam=args.exam)
        if args.save:
            args.save.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
        return report(saved, aggregate=args.aggregate)
    except Exception:
        if not args.aggregate:
            raise
        # A traceback, JSON error, or application exception could expose held-out details.
        print("Aggregate run could not complete.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
