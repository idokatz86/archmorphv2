"""A second, slower failure test, to compare with the real one on random systems.

It follows "What a link means" in docs/architecture.md and shares no code with the real test.
"""

import random
from typing import Any

HOLDERS = ("aws_subnet", "aws_vpc")
KEEPS = ("aws_sqs_queue", "aws_s3_bucket")
KINDS = (*HOLDERS, *KEEPS, "aws_lb", "aws_ecs_service", "aws_db_instance")
OK, WEAK, DOWN = 0, 1, 2

Link = tuple[str, str, str]


def health(nodes: dict[str, str], links: list[Link], failed: str) -> dict[str, int]:
    """Repeat the rules until nothing changes."""
    state = {n: DOWN if n == failed else OK for n in nodes}
    while True:
        new = {}
        for node in nodes:
            worst = state[node]
            groups: dict[str, set[str]] = {}
            for source, kind, target in links:
                if source == node and kind == "needs":
                    worst = max(worst, state[target])
                elif source == node and kind == "placed_in":
                    groups.setdefault(nodes[target], set()).add(target)
                elif source == node and kind == "sends_to" and nodes[node] not in KEEPS:
                    groups.setdefault("requests", set()).add(target)
            for group in groups.values():
                states = [state[n] for n in group]
                worst = max(worst, DOWN if min(states) == DOWN else WEAK if any(states) else OK)
            new[node] = worst
        if new == state:
            return state
        state = new


def cut_off(nodes: dict[str, str], links: list[Link], state: dict[str, int]) -> dict[str, int]:
    """Take everything behind a stopped part, then give back what still has a way in."""
    calls = {(source, target) for source, kind, target in links if kind == "sends_to"}
    lost = {n for n in nodes if state[n] == DOWN}
    while more := {b for a, b in calls if a in lost} - lost:
        lost |= more
    lost -= {n for n in nodes if state[n] == DOWN}
    while back := {
        n for n in lost if any(state[a] != DOWN and a not in lost for a, b in calls if b == n)
    }:
        lost -= back
    result = {n: DOWN if n in lost else OK for n in nodes}
    for a, b in calls:
        if b not in lost and (a in lost or state[a] == DOWN):
            result[b] = WEAK
    return result


def solve(nodes: dict[str, str], links: list[Link], failed: str) -> tuple[dict[str, str], set[str]]:
    state = health(nodes, links, failed)
    ways_in = cut_off(nodes, links, state)
    affected = {}
    for n in nodes:
        if state[n] == DOWN:
            affected[n] = "failed"
        elif ways_in[n] == DOWN:
            affected[n] = "unreachable"
        elif WEAK in (state[n], ways_in[n]):
            affected[n] = "degraded"
    if_needed = [(a, "needs" if kind == "unknown" else kind, b) for a, kind, b in links]
    unsure = health(nodes, if_needed, failed)
    return affected, {n for n in nodes if unsure[n] and n not in affected}


def random_cases(count: int) -> list[dict[str, Any]]:
    """The same systems every time, so that a difference can be repeated."""
    rng = random.Random(2026)
    cases = []
    for number in range(count):
        names = [f"n{i}" for i in range(rng.randint(2, 8))]
        nodes = {name: rng.choice(KINDS) for name in names}
        pairs = {(rng.choice(names), rng.choice(names)) for _ in range(rng.randint(1, 12))}
        links = [
            (a, rng.choices(("needs", "sends_to", "placed_in", "unknown"), (4, 4, 2, 1))[0], b)
            for a, b in sorted(pairs)
            if a != b
        ]
        failed = rng.choice(names)
        affected, unknown = solve(nodes, links, failed)
        cases.append(
            {
                "name": f"random {number}: {failed} fails, links {links}",
                "nodes": {name: {"kind": kind} for name, kind in nodes.items()},
                "links": links,
                "fail": {"type": "node", "value": failed},
                "affected": affected,
                "unknown": sorted(unknown),
            }
        )
    return cases
