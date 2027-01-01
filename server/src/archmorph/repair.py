"""The smallest repairs of a broken promise that leave every other promise as good as it was.

Each repair is checked with ``check_promises`` on the whole changed design. Code answers,
never a model.
"""

from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterator
from itertools import combinations_with_replacement, count
from time import perf_counter
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from archmorph.graph import Connection, Evidence, Graph, Id, Node, check_size, region_of
from archmorph.promises import (
    APPROVAL,
    Promise,
    PromiseAnswer,
    PromiseRequest,
    check_promises,
)
from archmorph.stress import _zones, home_region

router = APIRouter(prefix="/api/promises", tags=["promises"])

GATEWAY = "archmorph_tool_gateway"
MAX_REPAIRS = 3
# Stops in time for an answer within 3 seconds.
MAX_SECONDS = 2.0
# Worse is further down: a promise that held and then cannot be told has got worse.
RANK = {"holds": 0, "cannot_tell": 1, "broken": 2}
ChangeType = Literal["approval", "gateway", "second_zone", "remove_link"]
# Among repairs with as many changes: an approval first, removing a link last.
ORDER: dict[str, int] = {"approval": 0, "gateway": 1, "second_zone": 2, "remove_link": 3}
PROPOSED = Evidence(source="Proposed by a repair of a promise.", status="proposed")


class RepairRequest(PromiseRequest):
    promise_id: Id = Field(description="The ID of the broken promise to repair.")


class Change(BaseModel):
    """One change. ``link_id`` is the link that gets an approval or a gateway, or is removed.
    ``node_id`` and ``zone`` name the part that gets a second zone."""

    type: ChangeType
    link_id: str | None = Field(default=None, exclude_if=lambda value: value is None)
    node_id: str | None = Field(default=None, exclude_if=lambda value: value is None)
    zone: str | None = Field(default=None, exclude_if=lambda value: value is None)


class Repair(BaseModel):
    graph: Graph
    changes: list[Change]
    action: str = Field(description="One sentence that says what to do.")
    cost: str = Field(description="One sentence that says what it costs.")
    answers: list[PromiseAnswer] = Field(description="Every promise on the changed design.")


class RepairResult(BaseModel):
    repairs: list[Repair] = Field(max_length=MAX_REPAIRS)
    tried: int = Field(description="Combinations of changes that were checked.")
    combinations: int = Field(description="Combinations of one or two changes there are.")
    complete: bool = Field(description="False when time ran out before every one was tried.")
    note: str


class _Candidate:
    def __init__(self, change: Change, touches: frozenset[str], action: str, cost: str) -> None:
        self.change = change
        self.touches = touches
        self.action = action
        self.cost = cost
        # For a removed link: its source, target and whether it places, the names of its
        # ends, and how many such links the design has.
        self.ends: tuple[str, str, bool] | None = None
        self.names = ("", "")
        self.links = 0


class _Candidates:
    """Every single change in the order it is tried: by type, then those on the broken way.

    A second zone is made only when it is asked for. A design may give thousands of parts
    one zone each in a region where thousands of other zones are used, and all of those
    changes would not fit in the time or the memory.
    """

    def __init__(self, graph: Graph, near: frozenset[str] = frozenset()) -> None:
        ends = {link.id: {link.source, link.target} for link in graph.connections}
        links = _link_candidates(graph)

        def far(candidate: _Candidate) -> int:
            return 0 if ends[candidate.change.link_id or ""] & near else 1

        def of(kind: str) -> list[_Candidate]:
            return sorted((c for c in links if c.change.type == kind), key=far)

        self._before = of("approval") + of("gateway")
        self._after = of("remove_link")
        self._blocks = sorted(_zone_blocks(graph), key=lambda b: 0 if b[0].id in near else 1)
        self._starts: list[int] = []
        self._zones = 0
        for _, shared, _ in self._blocks:
            self._starts.append(self._zones)
            self._zones += len(shared) - 1
        self.groups: dict[int, range] = {}
        start = 0
        for kind, size in (
            ("approval", len(self._before) // 2),
            ("gateway", len(self._before) // 2),
            ("second_zone", self._zones),
            ("remove_link", len(self._after)),
        ):
            if size:
                self.groups[ORDER[kind]] = range(start, start + size)
            start += size

    def __len__(self) -> int:
        return len(self._before) + self._zones + len(self._after)

    def __getitem__(self, index: int) -> _Candidate:
        if not 0 <= index < len(self):
            raise IndexError(index)
        if index < len(self._before):
            return self._before[index]
        index -= len(self._before)
        if index >= self._zones:
            return self._after[index - self._zones]
        block = bisect_right(self._starts, index) - 1
        node, shared, own = self._blocks[block]
        offset = index - self._starts[block]
        zone = shared[offset + (offset >= own)]
        return _Candidate(
            Change(type="second_zone", node_id=node.id, zone=zone),
            frozenset({f"node:{node.id}"}),
            f"Give {node.name} a second zone, {zone}.",
            f"Then {node.name} must run in two zones, which costs more.",
        )

    def __iter__(self) -> Iterator[_Candidate]:
        return (self[i] for i in range(len(self)))


def _candidates(graph: Graph) -> _Candidates:
    return _Candidates(graph)


def _link_candidates(graph: Graph) -> list[_Candidate]:
    names = {node.id: node.name for node in graph.nodes}
    found: list[_Candidate] = []
    for link in graph.connections:
        if link.kind == "placed_in" or link.source == link.target:
            continue
        source, target = names[link.source], names[link.target]
        touches = frozenset({f"link:{link.id}"})
        found.append(
            _Candidate(
                Change(type="approval", link_id=link.id),
                touches,
                f"Put an approval by a person between {source} and {target}.",
                f"Then a person must approve each request from {source} to {target}.",
            )
        )
        found.append(
            _Candidate(
                Change(type="gateway", link_id=link.id),
                touches,
                f"Put a gateway for agents between {source} and {target}.",
                f"Then each request from {source} to {target} passes one more part.",
            )
        )
    pairs = Counter(
        (link.source, link.target, link.kind == "placed_in") for link in graph.connections
    )
    for link in graph.connections:
        source, target = names[link.source], names[link.target]
        ends = (link.source, link.target, link.kind == "placed_in")
        candidate = _Candidate(
            Change(type="remove_link", link_id=link.id),
            frozenset({f"link:{link.id}"}),
            f"Remove the link from {source} to {target}.",
            _removal_cost(source, target, ends[2], pairs[ends] - 1),
        )
        candidate.ends = ends
        candidate.names = (source, target)
        candidate.links = pairs[ends]
        found.append(candidate)
    return found


def _removal_cost(source: str, target: str, placed: bool, left: int) -> str:
    """Describe only the removed links: another way between the parts may remain."""
    if placed:
        if left:
            return f"Then {source} is placed in {target} by {left} link{'s' * (left > 1)} only."
        return f"Then {source} is no longer placed in {target}."
    if left:
        return f"Then {source} talks to {target} directly over {left} link{'s' * (left > 1)} only."
    return f"Then {source} no longer talks to {target} directly."


def _cost(chosen: tuple[_Candidate, ...]) -> str:
    first = chosen[0]
    if len(chosen) == 2 and first.ends is not None and first.ends == chosen[1].ends:
        # Two links between the same parts are removed: say once what is left.
        return _removal_cost(*first.names, first.ends[2], first.links - 2)
    return _joined([c.cost for c in chosen])


def _region_key(node: Node, zone: str) -> tuple[str, str] | None:
    """The cloud and region in which ``zone`` of ``node`` is one of the zones."""
    region = home_region(node) if node.provider == "azure" else region_of(node.provider, zone)
    return None if region is None else (node.provider, region)


def _zone_blocks(graph: Graph) -> list[tuple[Node, list[str], int]]:
    """Each part in one zone, with the sorted zones its cloud uses in the region of that
    zone, and where its own zone is among them. The other zones are its second zones."""
    used: dict[tuple[str, str], set[str]] = {}
    for node in graph.nodes:
        for zone in _zones(node):
            key = _region_key(node, zone)
            if key is not None:
                used.setdefault(key, set()).add(zone)
    shared = {key: sorted(zones) for key, zones in used.items()}
    blocks = []
    for node in graph.nodes:
        zones = _zones(node)
        if len(zones) != 1:
            continue
        (zone,) = zones
        key = _region_key(node, zone)
        if key is None or (node.provider != "azure" and key[1] == zone):
            continue
        same = shared[key]
        if len(same) > 1:
            blocks.append((node, same, bisect_left(same, zone)))
    return blocks


def _apply(graph: Graph, candidates: tuple[_Candidate, ...], prefix: str) -> Graph:
    nodes = list(graph.nodes)
    links = list(graph.connections)
    by_id = {link.id: link for link in links}
    for index, candidate in enumerate(candidates):
        change = candidate.change
        if change.type == "second_zone":
            # The part has one zone, maybe written several ways; keep one spelling of it.
            nodes = [
                node.model_copy(
                    update={"zones": [*(node.zones[:1] or sorted(_zones(node))), change.zone]}
                )
                if node.id == change.node_id
                else node
                for node in nodes
            ]
            continue
        link = by_id[change.link_id or ""]
        links = [item for item in links if item.id != link.id]
        if change.type == "remove_link":
            continue
        source = next(node for node in graph.nodes if node.id == link.source)
        new_id = f"{prefix}-{index}"
        nodes.append(
            Node(
                id=new_id,
                name="Approval by a person" if change.type == "approval" else "Gateway for agents",
                kind=APPROVAL if change.type == "approval" else GATEWAY,
                provider=source.provider,
                region=source.region,
                zones=list(source.zones),
                evidence=PROPOSED,
            )
        )
        for end, (start, stop) in (("in", (link.source, new_id)), ("out", (new_id, link.target))):
            links.append(
                Connection(
                    id=f"{new_id}-{end}",
                    source=start,
                    target=stop,
                    kind=link.kind,
                    kind_status="proposed",
                    evidence=PROPOSED,
                )
            )
    return graph.model_copy(update={"nodes": nodes, "connections": links})


def _joined(sentences: list[str]) -> str:
    """Join sentences that each end in a full stop into one sentence."""
    first, *rest = (sentence.rstrip(".") for sentence in sentences)
    for sentence in rest:
        sentence = sentence.removeprefix("Then ")
        first += f", and {sentence[0].lower()}{sentence[1:]}"
    return first + "."


def _answer(graph: Graph, promises: list[Promise]) -> list[PromiseAnswer] | None:
    try:
        check_size(graph)
        return check_promises(graph, promises).answers
    except ValueError:
        return None


def repair_promise(graph: Graph, promises: list[Promise], promise_id: str) -> RepairResult:
    """Find at most three repairs of one or two changes that make a broken promise hold and
    make no other promise worse."""
    start = perf_counter()
    before = check_promises(graph, promises).answers
    position = next((i for i, p in enumerate(promises) if p.id == promise_id), None)
    if position is None:
        raise ValueError(f"No promise has the ID {promise_id}.")
    if before[position].answer != "broken":
        raise ValueError(f"Promise {promise_id} is not broken, so it needs no repair.")
    broken = promises[position]
    taken = [node.id for node in graph.nodes] + [link.id for link in graph.connections]
    prefix = next(
        f"repair{i}" for i in count() if not any(t.startswith(f"repair{i}") for t in taken)
    )
    near = frozenset(part for way in before[position].ways for part in way.path)
    candidates = _Candidates(graph, near)
    total = len(candidates) + len(candidates) * (len(candidates) - 1) // 2
    repairs: list[Repair] = []
    repaired: list[set[int]] = []
    idle: set[int] = set()
    tried = 0
    complete = True

    def combinations() -> Iterator[tuple[int, ...]]:
        yield from ((i,) for i in range(len(candidates)))
        groups = candidates.groups
        for first, second in combinations_with_replacement(sorted(groups), 2):
            for i in groups[first]:
                if i in idle:
                    continue
                later = groups[second]
                if first == second:
                    later = range(i + 1, later.stop)
                for j in later:
                    if j not in idle:
                        yield (i, j)

    for combination in combinations():
        if len(repairs) == MAX_REPAIRS:
            break
        if perf_counter() - start > MAX_SECONDS:
            complete = False
            break
        chosen = tuple(candidates[i] for i in combination)
        if len(chosen) == 2 and chosen[0].touches & chosen[1].touches:
            continue
        if any(done <= set(combination) for done in repaired):
            continue
        tried += 1
        changed = _apply(graph, chosen, prefix)
        alone = _answer(changed, [broken])
        answer = alone[0].answer if alone else None
        if len(chosen) == 1 and chosen[0].change.type == "gateway" and answer == "broken":
            # A gateway is only offered when it alone changes an answer.
            idle.add(combination[0])
        if answer != "holds":
            continue
        after = _answer(changed, promises)
        if after is None or any(
            RANK[new.answer] > RANK[old.answer] for new, old in zip(after, before, strict=True)
        ):
            continue
        repaired.append(set(combination))
        repairs.append(
            Repair(
                graph=changed,
                changes=[c.change for c in chosen],
                action=_joined([c.action for c in chosen]),
                cost=_cost(chosen),
                answers=after,
            )
        )
    return RepairResult(
        repairs=repairs,
        tried=tried,
        combinations=total,
        complete=complete,
        note=_note(repairs, tried, total, complete),
    )


def _note(repairs: list[Repair], tried: int, total: int, complete: bool) -> str:
    kinds = "approvals, gateways for agents, second zones and removed links"
    if not complete:
        return (
            f"Not everything was tried: time ran out after {tried} of {total} combinations of "
            f"one or two changes ({kinds}). A repair may still exist."
        )
    if repairs:
        return f"Checked {tried} of {total} combinations of one or two changes ({kinds})."
    return (
        f"No repair was found among {tried} of {total} combinations of one or two changes "
        f"({kinds}). The others change one thing twice or add a gateway that alone changes "
        "nothing. A larger change may still work."
    )


@router.post("/repair", response_model=RepairResult)
def repair(request: RepairRequest) -> RepairResult:
    """Find at most three small repairs for one broken promise."""
    try:
        return repair_promise(request.graph, request.promises, request.promise_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
