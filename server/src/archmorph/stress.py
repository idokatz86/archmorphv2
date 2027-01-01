import heapq
from collections import defaultdict, deque
from collections.abc import Collection, Mapping
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from archmorph.catalog import keeps_what_it_gets
from archmorph.graph import (
    Graph,
    LinkKind,
    Node,
    location_key,
    parent_path,
    path_shortened_field,
    region_of,
)

router = APIRouter(prefix="/api/stress", tags=["stress"])


class Failure(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["node", "zone", "region"]
    value: str
    region: str | None = Field(
        default=None,
        exclude_if=lambda region: region is None,
        description="Only for an Azure zone, which is a number in a region. It may be left out "
        "when all Azure parts with a zone are in one region.",
    )

    @field_validator("value")
    @classmethod
    def value_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("failure value must not be blank")
        return value


class FailureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: Graph
    failure: Failure


Status = Literal["failed", "unreachable", "degraded"]


class Effect(BaseModel):
    node_id: str
    status: Status
    path: list[str]
    path_shortened: bool = path_shortened_field()


class NothingLostError(ValueError):
    """No part is known to be in the place that is lost."""


class FailureResult(BaseModel):
    """Paths run from the directly impacted node to the affected node, along the links.

    An unreachable node's path reaches it along the requests from a failed node.
    Unknown nodes are not included in the unaffected count. A node can be both
    unknown by location and affected through a dependency. A node that is unknown
    only because of a link appears in ``unknown`` only when nothing certain is known.
    """

    affected: list[Effect]
    unknown: list[str]
    total: int
    affected_count: int
    unaffected_count: int


def _zones(node: Node) -> set[str]:
    """Return the common form of the zones of a node, including a zone given as its location."""
    zones = {location_key(zone) for zone in node.zones}
    if not zones and node.region and node.provider in {"aws", "gcp"}:
        region = region_of(node.provider, node.region)
        if region is not None and region != location_key(node.region):
            zones.add(location_key(node.region))
    return zones


def home_region(node: Node) -> str | None:
    """Return the region of a part, also when only its AWS or Google Cloud zones are known."""
    if node.region:
        return region_of(node.provider, node.region)
    if node.provider not in {"aws", "gcp"}:
        return None
    regions = {region_of(node.provider, zone) for zone in _zones(node)}
    region = regions.pop() if len(regions) == 1 else None
    return None if region in _zones(node) else region


def azure_zones(graph: Graph) -> set[tuple[str | None, str]]:
    """Return the region and number of each Azure zone; the region is None when not known."""
    return {
        (region_of("azure", node.region) if node.region else None, zone)
        for node in graph.nodes
        if node.provider == "azure"
        for zone in _zones(node)
    }


def azure_region(graph: Graph, failure: Failure, value: str) -> str | None:
    """Return the region of an Azure zone that fails, or None when the zone is not in Azure."""
    zones = azure_zones(graph)
    if not any(zone == value for _, zone in zones):
        return None
    if failure.region is not None:
        region = region_of("azure", failure.region)
        if region is None:
            raise ValueError("The region of the zone that fails must not be blank")
        return region
    regions = {region for region, _ in zones}
    region = regions.pop()
    if regions or region is None:
        raise ValueError("Azure zone failures require a region; zone-only requests are ambiguous")
    return region


def analyze_failure(
    graph: Graph, failure: Failure, paths: bool = True, also_lost: Collection[str] = ()
) -> FailureResult:
    """Calculate failure effects; failed dependencies take precedence over degraded ones.

    Locations match by their common form, so ``West Europe`` is ``westeurope``.
    A region failure also fails parts located in a zone of that region. Without ``paths``,
    each path is empty, which is much faster in a long chain. Parts in ``also_lost`` fail
    as well, such as the parts whose location is unknown, to find the worst case.
    """
    return _analyze(graph, failure, paths, also_lost)[0]


def failure_causes(
    graph: Graph, failure: Failure, also_lost: Collection[str] = ()
) -> tuple[FailureResult, dict[str, str | None]]:
    """Calculate failure effects without paths, with the part that each affected part is
    affected because of, by the same rules for queues, placements and several receivers.
    Followed back, the causes give the whole way from what was lost to a part."""
    return _analyze(graph, failure, False, also_lost)


def _analyze(
    graph: Graph, failure: Failure, paths: bool, also_lost: Collection[str]
) -> tuple[FailureResult, dict[str, str | None]]:
    value = location_key(failure.value)
    lost_region = azure_region(graph, failure, value) if failure.type == "zone" else None

    failed: set[str] = set()
    degraded: set[str] = set()
    unknown: set[str] = set()

    for node in graph.nodes:
        if failure.type == "node":
            if node.id == failure.value:
                failed.add(node.id)
        elif failure.type == "region":
            region = home_region(node)
            if region is None:
                unknown.add(node.id)
            elif value in {region, location_key(node.region or "")}:
                failed.add(node.id)
        elif not (zones := _zones(node)):
            unknown.add(node.id)
        elif value in zones:
            if lost_region and node.provider == "azure":
                region = region_of("azure", node.region) if node.region else None
                if region != lost_region:
                    if region is None:
                        unknown.add(node.id)
                    continue
            if zones == {value}:
                failed.add(node.id)
            else:
                degraded.add(node.id)

    if not failed and not degraded and not also_lost:
        raise NothingLostError("failure does not match any node")
    failed |= set(also_lost)
    degraded -= failed
    unknown -= failed

    return _spread(graph, failed, degraded, unknown, paths)


def _spread(
    graph: Graph, failed: set[str], degraded: set[str], unknown: set[str], with_paths: bool
) -> tuple[FailureResult, dict[str, str | None]]:
    """Follow the links from the parts hit first, by the rules in "What a link means".

    Failure spreads first, then weakening, then "we cannot tell", and reachability last,
    so it never changes who fails. Every step takes the shortest path and breaks ties by
    ID, so the answer does not depend on the order of parts and links.
    """

    def route(node_id: str, parents: Mapping[str, str | None]) -> tuple[list[str], bool]:
        return parent_path(node_id, parents) if with_paths else ([], False)

    kinds = {node.id: node.kind for node in graph.nodes}
    incoming: dict[str, set[tuple[str, LinkKind]]] = defaultdict(set)
    sends_to: dict[str, set[str]] = defaultdict(set)
    senders: dict[str, set[str]] = defaultdict(set)
    placed: dict[tuple[str, str], set[str]] = defaultdict(set)
    for link in graph.connections:
        if (link.source, link.kind) in incoming[link.target]:
            continue
        incoming[link.target].add((link.source, link.kind))
        if link.kind == "sends_to":
            sends_to[link.source].add(link.target)
            senders[link.target].add(link.source)
        elif link.kind == "placed_in":
            placed[(link.source, kinds[link.target])].add(link.target)
    # A queue or a bucket keeps what it gets, so a receiver that stops does not harm it.
    sources = {
        target: sorted(
            (source, kind)
            for source, kind in links
            if kind != "sends_to" or not keeps_what_it_gets(kinds[source])
        )
        for target, links in incoming.items()
    }

    statuses: dict[str, Status] = {}
    parents: dict[str, str | None] = {}
    depths: dict[str, int] = {}
    lost_targets: dict[str, int] = defaultdict(int)
    lost_places: dict[tuple[str, str], int] = defaultdict(int)

    def settle(queue: list[tuple[int, str, str]], status: Status) -> None:
        """Give parts a status in order of path length, then ID, then the ID of the cause."""
        heapq.heapify(queue)
        while queue:
            depth, node_id, parent = heapq.heappop(queue)
            if node_id in statuses:
                continue
            statuses[node_id] = status
            parents[node_id] = parent or None
            depths[node_id] = depth
            for source, kind in sources.get(node_id, []):
                if source in statuses or kind == "unknown":
                    continue
                if status == "failed" and kind == "sends_to":
                    lost_targets[source] += 1
                    if lost_targets[source] < len(sends_to[source]):
                        continue
                elif status == "failed" and kind == "placed_in":
                    place = (source, kinds[node_id])
                    lost_places[place] += 1
                    if lost_places[place] < len(placed[place]):
                        continue
                heapq.heappush(queue, (depth + 1, source, node_id))

    def shorten(first: set[str]) -> None:
        """Give each failed part the shortest way back to what was lost. A part that fails
        when all of several targets have failed got the last of them as its cause."""
        behind = dict.fromkeys(first, 0)
        because: dict[str, str | None] = dict.fromkeys(first)
        queue = deque(sorted(first))
        while queue:
            node_id = queue.popleft()
            for source, kind in sources.get(node_id, []):
                if source in behind or source not in hit or kind == "unknown":
                    continue
                if kind == "sends_to" and not sends_to[source] <= hit:
                    continue
                if kind == "placed_in" and not placed[(source, kinds[node_id])] <= hit:
                    continue
                behind[source], because[source] = behind[node_id] + 1, node_id
                queue.append(source)
        depths.update(behind)
        parents.update(because)

    settle([(0, node_id, "") for node_id in failed], "failed")
    hit = set(statuses)
    shorten(failed)

    # A failed target weakens a load balancer or what is placed in it, unless that fails too.
    weakened = [(0, node_id, "") for node_id in degraded]
    for node_id in hit:
        for source, kind in sources.get(node_id, []):
            if kind in {"sends_to", "placed_in"} and source not in statuses:
                weakened.append((depths[node_id] + 1, source, node_id))
    settle(weakened, "degraded")

    # A link of unknown meaning to an affected part, and everything that relies on that part.
    cannot_tell: set[str] = set()
    queue = [
        source
        for node_id in statuses
        for source, kind in sources.get(node_id, [])
        if kind == "unknown" and source not in statuses
    ]
    while queue:
        node_id = queue.pop()
        if node_id not in cannot_tell:
            cannot_tell.add(node_id)
            queue.extend(source for source, _ in sources.get(node_id, []) if source not in statuses)

    paths = {node_id: route(node_id, parents) for node_id in statuses}

    # Requests stop at a failed part. Behind it, a part cannot be reached when all its
    # senders have failed or cannot be reached. A part that cannot be reached still works.
    cut: set[str] = set()
    queue = list(hit)
    while queue:
        for target in sends_to[queue.pop()]:
            if target not in hit and target not in cut:
                cut.add(target)
                queue.append(target)
    queue = [n for n in cut if any(s not in hit and s not in cut for s in senders[n])]
    while queue:
        node_id = queue.pop()
        if node_id in cut:
            cut.discard(node_id)
            queue.extend(target for target in sends_to[node_id] if target in cut)

    # These paths begin at a failed part and follow the requests. The failed part is the
    # one nearest to what was lost, counted along the whole way.
    requests: dict[str, str | None] = dict.fromkeys(hit)
    steps = {s: depths[s] for s in hit}
    reach = [(depths[s] + 1, n, s) for s in hit for n in sends_to[s] if n in cut]
    heapq.heapify(reach)
    while reach:
        depth, node_id, parent = heapq.heappop(reach)
        if node_id in steps:
            continue
        statuses[node_id] = "unreachable"
        requests[node_id] = parent
        steps[node_id] = depth
        paths[node_id] = route(node_id, requests)
        for target in sends_to[node_id]:
            if target in cut and target not in steps:
                heapq.heappush(reach, (depth + 1, target, node_id))

    # A part that lost some of its ways in is weakened.
    for node_id in senders.keys() - statuses.keys():
        causes = [(steps[s], s) for s in senders[node_id] if s in steps]
        if causes:
            statuses[node_id] = "degraded"
            requests[node_id] = min(causes)[1]
            paths[node_id] = route(node_id, requests)

    affected = [
        Effect(
            node_id=node_id,
            status=statuses[node_id],
            path=paths[node_id][0],
            path_shortened=paths[node_id][1],
        )
        for node_id in sorted(statuses)
    ]
    unknown = unknown | (cannot_tell - statuses.keys())
    # A part that cannot be reached goes back along the requests to a failed part, and on.
    because = parents | {node_id: requests[node_id] for node_id in requests.keys() - hit}
    result = FailureResult(
        affected=affected,
        unknown=sorted(unknown),
        total=len(graph.nodes),
        affected_count=len(affected),
        unaffected_count=len(graph.nodes) - len(statuses.keys() | unknown),
    )
    return result, because


@router.post("/failure")
def failure(request: FailureRequest) -> FailureResult:
    """Analyze a single node, zone, or region failure."""
    try:
        return analyze_failure(request.graph, request.failure)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
