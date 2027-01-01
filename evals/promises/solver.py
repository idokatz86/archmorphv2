"""Independent promises oracle; it imports no server code."""

import json
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cache, cached_property
from itertools import pairwise, product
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
Link = tuple[str, str, str]
Zone = tuple[str, str]  # Empty region for globally named AWS/GCP zones.
LINK_MEANINGS = (None, "needs", "sends_to", "placed_in")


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
    if source == approval or not all(shortest(possible, source, target) for target in targets):
        return {"status": "holds"}
    outgoing: dict[str, list[str]] = {}
    for a, b, _ in possible:
        outgoing.setdefault(a, []).append(b)
    steps = {
        step
        for target in targets
        for path in simple_paths(source, {target}, outgoing)
        for step in pairwise(path)
    }
    return uncertain({fact for a, b, fact in possible if fact is not None and (a, b) in steps})


def simple_paths(
    source: str, targets: set[str], outgoing: dict[str, list[str]]
) -> Iterator[PathOfParts]:
    def walk(path: PathOfParts) -> Iterator[PathOfParts]:
        if path[-1] in targets:
            yield path
        for end in outgoing.get(path[-1], ()):
            if end not in path:
                yield from walk((*path, end))

    return walk((source,))


def relevant_parts(nodes: dict[str, Record], links: list[list[str]], target: str) -> set[str]:
    """Follow potential senders back, then follow anything that could stop those parts."""
    incoming = {target}
    while True:
        more = {a for a, k, b in links if k in {"sends_to", "unknown"} and b in incoming}
        if more <= incoming:
            break
        incoming.update(more)
    while True:
        more = {
            b
            for a, k, b in links
            if a in incoming and (k != "sends_to" or nodes[a]["kind"] not in RETAINS)
        }
        if more <= incoming:
            return incoming
        incoming.update(more)


class ConcreteSystem:
    """One interpretation of the links. Loss seeds can vary independently."""

    def __init__(self, nodes: dict[str, Record], links: list[Link]):
        groups: dict[tuple[str, str, str], set[str]] = {}
        self.nodes = set(nodes)
        self.senders: dict[str, set[str]] = {}
        self.receivers: dict[str, set[str]] = {}
        self.causes: list[tuple[str, set[str]]] = []
        for a, kind, b in links:
            if kind == "needs":
                self.causes.append((a, {b}))
            elif kind == "placed_in":
                groups.setdefault((a, kind, nodes[b]["kind"]), set()).add(b)
            elif kind == "sends_to":
                self.senders.setdefault(b, set()).add(a)
                self.receivers.setdefault(a, set()).add(b)
                if nodes[a]["kind"] not in RETAINS:
                    groups.setdefault((a, kind, ""), set()).add(b)
        self.causes.extend((a, ends) for (a, _, _), ends in groups.items())

    def downstream(self, roots: set[str], through: set[str]) -> set[str]:
        seen = roots.copy()
        pending = list(roots)
        while pending:
            new = (self.receivers.get(pending.pop(), set()) & through) - seen
            seen.update(new)
            pending.extend(new)
        return seen - roots

    def outcome(self, seeds: frozenset[str]) -> tuple[set[str], set[str]]:
        down = set(seeds)
        while more := {a for a, ends in self.causes if a not in down and ends <= down}:
            down.update(more)
        # A stopped sender exposes everything downstream. Only a route from
        # outside that affected area can keep a running part reachable.
        running = self.nodes - down
        exposed = self.downstream(down, running)
        reachable = self.downstream(running - exposed, exposed)
        return down, exposed - reachable

    def ways(self, target: str, seeds: frozenset[str]) -> set[PathOfParts]:
        down, cut = self.outcome(seeds)
        causes: dict[str, list[str]] = {}
        for a, ends in self.causes:
            if ends <= down:
                causes.setdefault(a, []).extend(ends)
        if target in down:
            return set(simple_paths(target, set(seeds), causes))
        if target not in cut:
            return set()
        backwards = {b: list(self.senders[b]) for b in cut}
        return {
            (*prefix, *suffix[1:])
            for prefix in simple_paths(target, down, backwards)
            for suffix in simple_paths(prefix[-1], set(seeds), causes)
        }


def location_key(value: str | None) -> str:
    return "".join((value or "").lower().split())


@dataclass
class Event:
    failure: Record
    definite: frozenset[str]
    optional: dict[str, set[Fact]]
    named: bool = True

    @cached_property
    def masks(self) -> list[frozenset[str]]:
        masks = [self.definite]
        for part in self.optional:
            masks += [seeds | {part} for seeds in masks]
        return masks

    def influential(self, results: tuple[bool, ...]) -> Iterator[Fact]:
        for index, facts in enumerate(self.optional.values()):
            bit = 1 << index
            if any(
                not mask & bit and value != results[mask | bit]
                for mask, value in enumerate(results)
            ):
                yield from facts


def fresh(labels: set[str]) -> str:
    return next(
        f"unrecorded-{i}" for i in range(len(labels) + 1) if f"unrecorded-{i}" not in labels
    )


def zone_region(zone: str) -> str:
    """The region in an AWS or Google Cloud zone name, or nothing for another name."""
    match = re.fullmatch(r"([a-z]+(?:-[a-z]+)+-\d+)[a-z]|([a-z]+-[a-z]+\d+)-[a-z]", zone)
    return (match[1] or match[2]) if match else ""


def home(location: str) -> str:
    """The region of a recorded location, which may be the name of a zone."""
    key = location_key(location)
    return zone_region(key) or key


def located(node: Record) -> Record:
    """Fill in what an AWS or Google Cloud zone name says about the place of a part."""
    if node["provider"] == "azure":
        return node
    zones, region = [z for z in node["zones"] if z], node["region"]
    if not zones and zone_region(location_key(region)):
        zones = [region]
    homes = {zone_region(location_key(zone)) for zone in zones}
    if not region and len(homes) == 1:
        region = homes.pop() or None
    return node | {"zones": zones, "region": region}


def zone_events(
    all_nodes: dict[str, Record], nodes: dict[str, Record], failure: Record, *, azure: bool
) -> list[Event]:
    zones = {part: {location_key(z) for z in n["zones"] if z} for part, n in all_nodes.items()}
    regions = {part: location_key(n["region"]) if azure else "" for part, n in all_nodes.items()}
    zoned_regions = {regions[p] for p, zs in zones.items() if zs}
    sole_region = next(iter(zoned_regions)) if len(zoned_regions) == 1 else ""
    known_numbers = set().union(*zones.values())
    known_regions = set(regions.values()) - {""}
    new_number, new_region = fresh(known_numbers), fresh(known_regions)

    def event(pair: Zone, description: Record, *, named: bool = True) -> Event:
        region, number = pair
        definite = set()
        optional = {}
        for part in nodes:
            zs, r = zones[part], regions[part]
            if (zs and zs != {number}) or (azure and r and r != region):
                continue
            # A zone name of AWS or Google Cloud holds its region: us-east-1a, us-central1-a.
            place = "" if azure else zone_region(number)
            if place and all_nodes[part]["region"] and home(all_nodes[part]["region"]) != place:
                continue
            facts = {(part, "zone")} if not zs else set()
            if azure and not r:
                facts.add((part, "region"))
            if facts:
                optional[part] = facts
            else:
                definite.add(part)
        return Event(description, frozenset(definite), optional, named)

    if failure["type"] == "zone":
        region = location_key(failure.get("region"))
        if azure and not region:
            if not sole_region:
                raise ValueError("Bare Azure zone loss requires one known region for zoned parts")
            region = sole_region
        return [event((region, location_key(failure["value"])), failure)]

    named_pairs = {
        (regions[p], number) for p, zs in zones.items() if not azure or regions[p] for number in zs
    }
    # Include possible outage locations as well as recorded zones. Fresh
    # labels stand for any number or region not named in the design.
    pairs = product(
        sorted(known_regions | {new_region}) if azure else [""],
        sorted(known_numbers | {new_number}),
    )
    events = []
    for region, number in pairs:
        description = {"type": "zone", "value": number}
        if azure and region != sole_region:
            description["region"] = region
        candidate = event(
            (region, number),
            description,
            named=(region, number) in named_pairs,
        )
        if candidate.definite or candidate.optional:
            events.append(candidate)
    return events


def completions(
    nodes: dict[str, Record], certain: list[Link], unknown: list[Fact]
) -> Iterator[tuple[tuple[str | None, ...], ConcreteSystem]]:
    for meanings in product(LINK_MEANINGS, repeat=len(unknown)):
        resolved = [(a, k, b) for (a, b), k in zip(unknown, meanings, strict=True) if k]
        yield meanings, ConcreteSystem(nodes, certain + resolved)


def location_signature(
    system: ConcreteSystem, target: str, events: list[Event], *, every_zone: bool
) -> tuple[tuple[bool, ...], ...]:
    @cache
    def fails(seeds: frozenset[str]) -> bool:
        down, cut = system.outcome(seeds)
        return target in down or target in cut

    # For a fixed topology, stopping more seeds cannot restore service. An
    # unknown zone may be multi-zone or regional, and an Azure zone number
    # without its region does not identify a known event. The least damaging
    # assessment for any_zone loses only the definite seeds of each event.
    # Otherwise one possible loss (one event's mask) suffices to break it.
    unavoidable = every_zone and any(fails(event.definite) for event in events)
    return tuple(tuple(unavoidable or fails(seeds) for seeds in event.masks) for event in events)


def survival(case: Record, promise: Record) -> list[Record]:
    all_nodes = {part: located(node) for part, node in parts(case).items()}
    target, failure = promise["target"], promise["failure"]
    relevant = relevant_parts(all_nodes, case["links"], target)
    nodes = {p: n for p, n in all_nodes.items() if p in relevant}
    links = [(a, k, b) for a, k, b in case["links"] if a in nodes and b in nodes]
    unknown = [(a, b) for a, k, b in links if k == "unknown"]
    certain = [(a, k, b) for a, k, b in links if k != "unknown"]
    loss = failure["type"]
    every_zone = loss == "any_zone"
    if loss in {"zone", "any_zone"}:
        events = zone_events(all_nodes, nodes, failure, azure=case["cloud"] == "azure")
    elif loss == "node":
        events = [Event(failure, frozenset({failure["value"]} & nodes.keys()), {})]
    else:
        region = location_key(failure["value"])
        events = [
            Event(
                failure,
                frozenset(
                    p for p, n in nodes.items() if n["region"] and home(n["region"]) == region
                ),
                {p: {(p, "region")} for p, n in nodes.items() if not n["region"]},
            )
        ]

    signatures = {
        meanings: location_signature(system, target, events, every_zone=every_zone)
        for meanings, system in completions(nodes, certain, unknown)
    }
    verdicts = {result for sig in signatures.values() for row in sig for result in row}
    if True not in verdicts:
        return [{"status": "holds"}]
    if False not in verdicts:
        return survival_witnesses(nodes, certain, unknown, events, target, every_zone)

    gaps = {
        fact
        for sig in signatures.values()
        for event, row in zip(events, sig, strict=True)
        for fact in event.influential(row)
    }
    for index, link in enumerate(unknown):
        if any(
            sig != signatures[(*ks[:index], None, *ks[index + 1 :])]
            for ks, sig in signatures.items()
        ):
            gaps.add(link)
    return [uncertain(gaps)]


def survival_witnesses(
    nodes: dict[str, Record],
    certain: list[Link],
    unknown: list[Fact],
    events: list[Event],
    target: str,
    every_zone: bool,
) -> list[Record]:
    # Intersect valid ways, not just shortest ways in each world: an uncertain
    # shortcut must not erase a longer certain way.
    candidates = [(event, None) for event in events if event.named]
    for _, system in completions(nodes, certain, unknown):
        remaining = []
        for event, paths in candidates:
            for seeds in event.masks:
                ways = system.ways(target, seeds)
                paths = ways if paths is None else paths & ways
                if not paths:
                    break
            if paths:
                remaining.append((event, paths))
        candidates = remaining
        if not candidates:
            # A certain break may have no shared trace across interpretations
            # (e.g. different known zones fail under different link meanings).
            # A missing location by itself is not evidence of a certain break.
            return [broken(())]
    length = min(len(path) for _, paths in candidates for path in paths)
    return [
        broken(path for path in paths if len(path) == length)
        | ({"failure": event.failure} if every_zone else {})
        for event, paths in candidates
        if any(len(path) == length for path in paths)
    ]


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


def key_agrees(expected: Record, hand: Record, promise: Record) -> bool:
    if not agrees(expected, hand, promise):
        return False
    return hand["status"] != "cannot_tell" or (
        set(map(tuple, hand["missing"])) == set(map(tuple, expected["missing"]))
    )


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
        disagreements = 0
        for number, case in enumerate(systems, 1):
            for i, check in enumerate(case["checks"], 1):
                promise, answer = check["promise"], check["answer"]
                actual = solve(case, promise)
                if not answer["reason"].strip() or not any(
                    key_agrees(expected, answer, promise) for expected in actual
                ):
                    disagreements += 1
                    if split == "practice":
                        problems.append(
                            f"{split} system {number}, promise {i}: hand and oracle disagree"
                        )
        if split == "exam" and disagreements:
            problems.append(f"Exam: {disagreements} hand and oracle disagreements")
    if problems:
        print("\n".join(problems))
        return 1
    print(f"Oracle agrees with all {sum(counts.values())} hand-worked answers ({dict(counts)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
