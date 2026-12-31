"""Independent promises oracle; it imports no server code."""

import json
from collections import Counter
from collections.abc import Iterable
from itertools import pairwise
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REGIONS = {"aws": "us-east-1", "azure": "westeurope", "gcp": "us-central1"}
COMPUTE = {
    "aws": "aws_lambda_function",
    "azure": "azurerm_linux_function_app",
    "gcp": "google_cloud_run_v2_service",
}
RETAINS = {
    "aws_sqs_queue",
    "aws_sns_topic",
    "aws_kinesis_stream",
    "aws_s3_bucket",
    "azurerm_servicebus_queue",
    "azurerm_servicebus_topic",
    "azurerm_eventhub",
    "azurerm_storage_account",
    "google_pubsub_topic",
    "google_storage_bucket",
}
UNTOLD_TARGETS = {
    "aws_lb",
    "azurerm_lb",
    "google_compute_forwarding_rule",
    "aws_sqs_queue",
    "aws_sns_topic",
    "azurerm_servicebus_queue",
    "azurerm_servicebus_topic",
    "google_pubsub_topic",
}

Record = dict[str, Any]
PathOfParts = tuple[str, ...]
Fact = tuple[str, str]
Edge = tuple[str, str, Fact | None]


def load(split: str) -> list[Record]:
    return json.loads((HERE / f"{split}.json").read_text(encoding="utf-8"))


def parts(case: Record) -> dict[str, Record]:
    cloud = case["cloud"]
    return {
        part: {
            "id": part,
            "name": part,
            "provider": cloud,
            "kind": COMPUTE[cloud],
            "region": REGIONS[cloud],
            "zones": [],
            **fields,
        }
        for part, fields in case["nodes"].items()
    }


def shortest(edges: list[Edge], source: str, target: str) -> list[PathOfParts]:
    """Keep whole paths; expand a part again only for another path of equal length."""
    layer = [(source,)]
    earlier: set[str] = set()
    while layer:
        found = [path for path in layer if path[-1] == target]
        if found:
            return sorted(found)
        earlier.update(path[-1] for path in layer)
        layer = list(
            {
                (*path, end)
                for path in layer
                for start, end, _ in edges
                if start == path[-1] and end not in earlier
            }
        )
    return []


def reach(case: Record, promise: Record) -> Record:
    links = case["links"]
    source = promise["source"]
    approval = promise.get("approval")
    targets = (
        [promise["data"], promise["exit"]]
        if promise["kind"] == "never_carries_out"
        else [promise["target"]]
    )
    possible: list[Edge] = [
        (a, b, (a, b) if kind == "unknown" else None) for a, kind, b in links if kind != "placed_in"
    ]
    for node, fields in parts(case).items():
        if fields["kind"] in UNTOLD_TARGETS and not any(
            a == node and kind == "sends_to" for a, kind, _ in links
        ):
            possible.extend(
                (node, a, (node, "sends_to"))
                for a, kind, b in links
                if b == node and kind == "needs"
            )
    possible = [(a, b, fact) for a, b, fact in possible if approval not in (a, b)]
    certain = [edge for edge in possible if edge[2] is None]
    paths = [shortest(certain, source, target) if source != approval else [] for target in targets]
    if all(paths):
        return broken(path for group in paths for path in group)
    alternatives = [
        known or (shortest(possible, source, target) if source != approval else [])
        for known, target in zip(paths, targets, strict=True)
    ]
    if not all(alternatives):
        return {"status": "holds"}
    return uncertain(
        {
            fact
            for known, group in zip(paths, alternatives, strict=True)
            if not known
            for path in group
            for start, end in pairwise(path)
            if (start, end, None) not in certain
            for a, b, fact in possible
            if (a, b) == (start, end) and fact is not None
        }
    )


def stop(
    nodes: dict[str, Record], links: list[list[str]], failure: Record, *, possible: bool
) -> tuple[dict[str, set[Fact]], list[Edge], set[str]]:
    """Find what stops, not what merely loses some service or its incoming traffic."""
    kind, value = failure["type"], failure["value"]
    seeds: dict[str, set[Fact]] = {}
    for part, fields in nodes.items():
        if kind == "node":
            if part == value:
                seeds[part] = set()
            continue
        locations = fields["zones"] if kind == "zone" else [fields["region"]]
        known = {location_key(loc) for loc in locations if loc}
        if known == {location_key(value)}:
            seeds[part] = set()
        elif possible and not known:
            seeds[part] = {(part, kind)}

    # Each group is one sufficient cause when every member stops.
    groups: dict[str, list[list[Edge]]] = {part: [] for part in nodes}
    for part, fields in nodes.items():
        grouped: dict[tuple[str, str], list[Edge]] = {}
        for a, k, b in links:
            if a != part:
                continue
            if k == "needs" or (possible and k == "unknown"):
                groups[part].append([(a, b, (a, b) if k == "unknown" else None)])
            elif k == "placed_in":
                grouped.setdefault((k, nodes[b]["kind"]), []).append((a, b, None))
            elif k == "sends_to" and fields["kind"] not in RETAINS:
                grouped.setdefault((k, ""), []).append((a, b, None))
        groups[part].extend(grouped.values())

    down = seeds.copy()
    while True:
        more: dict[str, set[Fact]] = {}
        for part in nodes.keys() - down.keys():
            for group in groups[part]:
                if all(b in down for _, b, _ in group):
                    facts = set().union(*(down[b] for _, b, _ in group))
                    more.setdefault(part, set()).update(facts | {f for _, _, f in group if f})
        if not more:
            break
        down.update(more)
    causes = [
        edge
        for group_list in groups.values()
        for group in group_list
        if all(b in down for _, b, _ in group)
        for edge in group
    ]
    return down, causes, set(seeds)


def location_key(value: str) -> str:
    return "".join(value.lower().split())


def survival(case: Record, promise: Record) -> list[Record]:
    nodes = parts(case)
    target, failure = promise["target"], promise["failure"]
    every_zone = failure["type"] == "any_zone"
    failures = [failure]
    if every_zone:
        zones = {location_key(z) for n in nodes.values() for z in n["zones"]}
        # A part with no recorded zones could be in an entirely unrecorded zone.
        unrecorded = next(
            f"unrecorded-{i}" for i in range(len(zones) + 1) if f"unrecorded-{i}" not in zones
        )
        failures = [{"type": "zone", "value": z} for z in sorted(zones | {unrecorded})]
    witnesses = []
    gaps: set[Fact] = set()
    for event in failures:
        down, causes, seeds = stop(nodes, case["links"], event, possible=False)
        if target in down:
            paths = [path for seed in seeds for path in shortest(causes, target, seed)]
            length = min(map(len, paths))
            witness = broken(path for path in paths if len(path) == length)
            if every_zone:
                witness["failure"] = event
            witnesses.append(witness)
        else:
            maybe, _, _ = stop(nodes, case["links"], event, possible=True)
            gaps.update(maybe.get(target, ()))
    if witnesses:
        length = min(len(w["paths"][0]) for w in witnesses)
        return [w for w in witnesses if len(w["paths"][0]) == length]
    return [uncertain(gaps) if gaps else {"status": "holds"}]


def broken(paths: Iterable[PathOfParts]) -> Record:
    return {"status": "broken", "paths": [list(path) for path in sorted(set(paths))]}


def uncertain(facts: set[Fact]) -> Record:
    return {"status": "cannot_tell", "missing": [list(fact) for fact in sorted(facts)]}


def solve(case: Record, promise: Record) -> list[Record]:
    if promise["kind"] == "keeps_working":
        return survival(case, promise)
    if promise["kind"] in {"never_reaches", "only_with_approval", "never_carries_out"}:
        return [reach(case, promise)]
    raise ValueError(f"Unknown kind: {promise['kind']}")


def agrees(expected: Record, actual: Record, promise: Record) -> bool:
    """Check structured facts, not the wording; any one shortest tie per goal suffices."""
    if expected["status"] != actual.get("status"):
        return False
    if expected["status"] == "broken":
        paths = actual.get("paths")
        if (
            not isinstance(paths, list)
            or not paths
            or any(not isinstance(path, list) or path not in expected["paths"] for path in paths)
        ):
            return False
        if expected.get("failure") != actual.get("failure"):
            return False
        return promise["kind"] != "never_carries_out" or (
            {path[-1] for path in paths} == {promise["data"], promise["exit"]}
        )
    if expected["status"] == "cannot_tell":
        facts = actual.get("missing")
        return (
            isinstance(facts, list) and bool(facts) and all(f in expected["missing"] for f in facts)
        )
    return True


def main() -> int:
    """Review both answer keys offline; do not call the product on either split."""
    splits = {name: load(name) for name in ("practice", "exam")}
    cases = splits["practice"] + splits["exam"]
    counts = Counter(check["answer"]["status"] for case in cases for check in case["checks"])
    problems = []
    if (
        [len(splits["practice"]), len(splits["exam"])] != [16, 8]
        or Counter(case["cloud"] for case in cases) != dict.fromkeys(REGIONS, 8)
        or len({case["name"] for case in cases}) != 24
        or any(len(case["checks"]) != 3 for case in cases)
        or sum(len(case["nodes"]) > 12 for case in cases) != 12
        or sum(
            any(n["kind"] == "archmorph_agent_runtime" for n in parts(case).values())
            for case in cases
        )
        != 8
        or counts["holds"] < 24
        or counts["cannot_tell"] < 18
    ):
        problems.append("The answer keys do not meet the exam composition rules.")
    for split, systems in splits.items():
        for number, case in enumerate(systems, 1):
            for i, check in enumerate(case["checks"], 1):
                promise, answer = check["promise"], check["answer"]
                actual = solve(case, promise)
                if not answer["reason"].strip() or not any(
                    agrees(expected, answer, promise) for expected in actual
                ):
                    problems.append(
                        f"{split} system {number}, promise {i}: hand and oracle disagree"
                    )
    if problems:
        print("\n".join(problems))
        return 1
    print(f"Oracle agrees with all {sum(counts.values())} hand-worked answers ({dict(counts)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
