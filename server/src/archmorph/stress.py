from collections import defaultdict, deque
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, field_validator

from archmorph.graph import (
    Graph,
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


class Effect(BaseModel):
    node_id: str
    status: Literal["failed", "degraded"]
    path: list[str]
    path_shortened: bool = path_shortened_field()


class FailureResult(BaseModel):
    """Paths run from the directly impacted node to the affected node.

    Unknown nodes are not included in the unaffected count. A node can be both
    unknown by location and affected through a dependency.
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


def analyze_failure(graph: Graph, failure: Failure) -> FailureResult:
    """Calculate failure effects; failed dependencies take precedence over degraded ones.

    Locations match by their common form, so ``West Europe`` is ``westeurope``.
    A region failure also fails parts located in a zone of that region.
    """
    value = location_key(failure.value)
    if failure.type == "zone" and any(
        node.provider == "azure" and value in _zones(node) for node in graph.nodes
    ):
        raise ValueError("Azure zone failures require a region; zone-only requests are ambiguous")

    failed: set[str] = set()
    degraded: set[str] = set()
    unknown: set[str] = set()

    for node in graph.nodes:
        if failure.type == "node":
            if node.id == failure.value:
                failed.add(node.id)
        elif failure.type == "region":
            region = region_of(node.provider, node.region) if node.region else None
            if region is None:
                unknown.add(node.id)
            elif value in {region, location_key(node.region or "")}:
                failed.add(node.id)
        elif not (zones := _zones(node)):
            unknown.add(node.id)
        elif value in zones:
            if zones == {value}:
                failed.add(node.id)
            else:
                degraded.add(node.id)

    if not failed and not degraded:
        raise ValueError("failure does not match any node")

    dependents: dict[str, list[str]] = defaultdict(list)
    for connection in graph.connections:
        dependents[connection.target].append(connection.source)
    for nodes in dependents.values():
        nodes.sort()

    parents: dict[str, str | None] = {}
    statuses: dict[str, Literal["failed", "degraded"]] = {}

    def propagate(roots: set[str], status: Literal["failed", "degraded"]) -> None:
        queue = deque(sorted(roots - statuses.keys()))
        for node_id in queue:
            parents[node_id] = None
            statuses[node_id] = status
        while queue:
            node_id = queue.popleft()
            for dependent in dependents[node_id]:
                if dependent not in statuses:
                    parents[dependent] = node_id
                    statuses[dependent] = status
                    queue.append(dependent)

    propagate(failed, "failed")
    propagate(degraded, "degraded")

    affected = []
    for node_id in sorted(statuses):
        path, shortened = parent_path(node_id, parents)
        affected.append(
            Effect(node_id=node_id, status=statuses[node_id], path=path, path_shortened=shortened)
        )

    return FailureResult(
        affected=affected,
        unknown=sorted(unknown),
        total=len(graph.nodes),
        affected_count=len(affected),
        unaffected_count=len(graph.nodes) - len(statuses.keys() | unknown),
    )


@router.post("/failure")
def failure(request: FailureRequest) -> FailureResult:
    """Analyze a single node, zone, or region failure."""
    try:
        return analyze_failure(request.graph, request.failure)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
