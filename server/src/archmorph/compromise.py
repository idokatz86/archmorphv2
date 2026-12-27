from collections import defaultdict, deque
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from archmorph.catalog import SENSITIVE_CAPABILITIES, lookup_terraform_type
from archmorph.graph import Graph

router = APIRouter(prefix="/api/stress", tags=["stress"])

LIMITS = [
    "Reach is based on dependencies only.",
    "Network rules, permissions and software flaws are not checked.",
    "Components that only depend on this one, such as a service behind a load balancer, "
    "are not listed.",
]


class CompromiseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: Graph
    node_id: str


class ReachableNode(BaseModel):
    node_id: str
    path: list[str]
    steps: int
    sensitivity: Literal["sensitive", "not_sensitive", "unknown"]
    crosses_tool_gateway: bool
    crosses_approval_step: bool


class CompromiseResult(BaseModel):
    reachable: list[ReachableNode]
    limits: list[str]


def analyze_compromise(graph: Graph, node_id: str) -> CompromiseResult:
    """Return shortest source-to-target dependency paths from a compromised node."""
    nodes = {node.id: node for node in graph.nodes}
    if node_id not in nodes:
        raise ValueError("node_id does not match any node in the graph.")

    adjacency: dict[str, set[str]] = defaultdict(set)
    for connection in graph.connections:
        adjacency[connection.source].add(connection.target)

    parents: dict[str, str | None] = {node_id: None}
    depths = {node_id: 0}
    root_kind = nodes[node_id].kind
    crosses_tool_gateway = {node_id: root_kind == "archmorph_tool_gateway"}
    crosses_approval_step = {node_id: root_kind == "archmorph_approval_step"}
    queue = deque([node_id])
    while queue:
        current = queue.popleft()
        for target in sorted(adjacency[current]):
            if target not in parents:
                parents[target] = current
                depths[target] = depths[current] + 1
                kind = nodes[target].kind
                crosses_tool_gateway[target] = (
                    crosses_tool_gateway[current] or kind == "archmorph_tool_gateway"
                )
                crosses_approval_step[target] = (
                    crosses_approval_step[current] or kind == "archmorph_approval_step"
                )
                queue.append(target)

    reachable = []
    for target in sorted(parents, key=lambda item: (depths[item], item)):
        path = _path(target, parents)
        capability = lookup_terraform_type(nodes[target].kind)
        if capability is None:
            sensitivity: Literal["sensitive", "not_sensitive", "unknown"] = "unknown"
        elif capability.name in SENSITIVE_CAPABILITIES:
            sensitivity = "sensitive"
        else:
            sensitivity = "not_sensitive"
        reachable.append(
            ReachableNode(
                node_id=target,
                path=path,
                steps=len(path) - 1,
                sensitivity=sensitivity,
                crosses_tool_gateway=crosses_tool_gateway[target],
                crosses_approval_step=crosses_approval_step[target],
            )
        )

    return CompromiseResult(reachable=reachable, limits=LIMITS)


def _path(node_id: str, parents: dict[str, str | None]) -> list[str]:
    path = []
    current: str | None = node_id
    while current is not None:
        path.append(current)
        current = parents[current]
    return path[::-1]


@router.post("/compromise", response_model=CompromiseResult)
def compromise(request: CompromiseRequest) -> CompromiseResult:
    try:
        return analyze_compromise(request.graph, request.node_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
