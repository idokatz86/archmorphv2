"""Check the designs that the real model makes from wishes. It costs money, so CI does not run it.

In server/, after `az login`, with ARCHMORPH_MODEL_ENDPOINT set:
uv run python ../evals/design/run.py [--exam] [case ...]
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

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


def check(case: dict[str, Any], design: dict[str, Any]) -> list[str]:
    """What is wrong with a design. It says nothing about taste."""
    kinds = {node["kind"] for node in design["nodes"]}
    linked = {end for link in design["connections"] for end in (link["source"], link["target"])}
    problems = [f"no {what}" for what, any_of in case["needs"].items() if not kinds & set(any_of)]
    problems += [f"has {kind}" for kind in case.get("avoid", []) if kind in kinds]
    engines = [s["value"] for n in design["nodes"] for s in n.get("settings") or []]
    if case.get("engine") and case["engine"] not in " ".join(map(str, engines)):
        problems.append(f"the database is not {case['engine']}, but {engines}")
    problems += [f"not linked: {n['name']}" for n in design["nodes"] if n["id"] not in linked]
    if len(design["nodes"]) > case.get("most", 28):
        problems.append(f"{len(design['nodes'])} parts")
    if "region" in case:
        needed = {kind for any_of in case["needs"].values() for kind in any_of}
        problems += [
            f"{n['name']} is in {n.get('region')}, not in {case['region']}"
            for n in design["nodes"]
            if (n["kind"] in needed or n.get("region")) and n.get("region") != case["region"]
        ]
    if not design["design"]["questions"]:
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Check designs from the live model.")
    parser.add_argument("--exam", action="store_true", help="use the held-out exam")
    parser.add_argument("--save", type=Path, help="write each design to this file, to read it")
    parser.add_argument("names", nargs="*", metavar="case", help="case names (default: all)")
    args = parser.parse_args()
    source = "exam.json" if args.exam else "wishes.json"
    cases = json.loads((HERE / source).read_text(encoding="utf-8"))
    if not cases:
        parser.error(f"{source} has no cases")
    unknown = set(args.names) - cases.keys()
    if unknown:
        parser.error(f"unknown cases in {source}: {', '.join(sorted(unknown))}")
    wanted = {
        kind
        for case in cases.values()
        for step in (case, *case.get("changes", []))
        for any_of in step["needs"].values()
        for kind in any_of
    }
    if wanted - KNOWN:
        print(f"Types that no design may use: {sorted(wanted - KNOWN)}")

    from archmorph.app import create_app

    client = TestClient(create_app())
    good = runs = 0
    saved: list[dict[str, Any]] = []
    for name in args.names or cases:
        case = cases[name]
        text, design = case["text"], None
        for step in (None, *case.get("changes", [])):
            body: dict[str, Any] = {"text": text}
            if step and design:
                graph = {key: design[key] for key in ("nodes", "connections")}
                body |= {"change": step["change"], "current": graph, "notes": design["design"]}
                text += f"\n\nChanged later: {step['change']}"
            started = time.monotonic()
            response = client.post("/api/design", json=body)
            seconds = time.monotonic() - started
            runs += 1
            label = f"{name}: {step['change']}" if step else name
            if response.status_code != 200:
                print(f"FAIL {label} {seconds:.0f}s\n     {response.text[:300]}")
                error = f"HTTP {response.status_code}"
                saved.append({"case": label, "problems": [error], "design": None})
                break
            answer = response.json()
            limit = {"most": step["most"]} if step and "most" in step else {}
            problems = check(case | limit, answer)
            if step and design:
                old = {node["id"] for node in design["nodes"]}
                new = [node for node in answer["nodes"] if node["id"] not in old]
                problems += [
                    f"no new part for {what}, only {sorted(n['kind'] for n in new)}"
                    for what, any_of in step["needs"].items()
                    if not {n["kind"] for n in new} & set(any_of)
                ]
                problems += lost(design, answer)
            design = answer
            good += not problems
            by_hand = (step or case).get("check_by_hand")
            saved.append(
                {"case": label, "problems": problems, "by_hand": by_hand, "design": answer}
            )
            result = "FAIL" if problems else "ok  "
            print(f"{result} {label} {seconds:.0f}s {len(answer['nodes'])} parts")
            for problem in dict.fromkeys(problems):
                print(f"     {problem}")
            if by_hand:
                print(f"     check by hand: {by_hand}")
    if args.save:
        args.save.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{good} of {runs} designs passed the automatic checks")
    return 0 if good == runs else 1


if __name__ == "__main__":
    sys.exit(main())
