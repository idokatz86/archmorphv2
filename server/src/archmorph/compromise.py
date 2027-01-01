from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from archmorph.catalog import SENSITIVE_CAPABILITIES, lookup_terraform_type
from archmorph.graph import (
    Graph,
    MarkName,
    follow_requests,
    parent_path,
    path_shortened_field,
)

router = APIRouter(prefix="/api/stress", tags=["stress"])

LIMITS = [
    "Reach follows requests and needs, not placement such as a subnet or a network.",
    "Network rules, permissions and software flaws are not checked.",
    "A service behind a load balancer is listed only when the design says that requests "
    "are sent to it.",
    "Parts behind a link of unknown meaning are listed separately. An attacker might or "
    "might not reach them.",
]


class CompromiseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: Graph
    node_id: str


class ReachableNode(BaseModel):
    node_id: str
    path: list[str]
    path_shortened: bool = path_shortened_field()
    steps: int
    sensitivity: Literal["sensitive", "not_sensitive", "unknown"]
    crosses_tool_gateway: bool
    crosses_approval_step: bool
    marks: list[MarkName] = Field(
        default_factory=list,
        exclude_if=lambda marks: not marks,
        description="The marks of the part. A part marked sensitive is sensitive whatever its "
        "type. Left out when the part has none.",
    )


class CompromiseResult(BaseModel):
    """``possible`` holds the sorted IDs of parts reached only through a link of unknown
    meaning. They are not in ``reachable``."""

    reachable: list[ReachableNode]
    possible: list[str]
    limits: list[str]


# Products that are only used between agents and tools. A general API gateway may be anything.
TOOL_GATEWAYS = {
    "archmorph_tool_gateway",
    "aws_bedrockagentcore_gateway",
    "google_network_services_agent_gateway",
}
# A general API gateway counts only when an agent runtime sends requests to it.
SHARED_GATEWAYS = {"azurerm_api_management"}
AGENT_RUNTIMES = {
    "archmorph_agent_runtime",
    "aws_bedrockagentcore_agent_runtime",
    "azurerm_cognitive_account_project",
    "google_vertex_ai_reasoning_engine",
}


def tool_gateways(graph: Graph) -> set[str]:
    """Return the IDs of the parts that act as a gateway between agents and tools."""
    runtimes = {node.id for node in graph.nodes if node.kind in AGENT_RUNTIMES}
    called = {
        link.target
        for link in graph.connections
        if link.kind == "sends_to" and link.source in runtimes
    }
    return {
        node.id
        for node in graph.nodes
        if node.kind in TOOL_GATEWAYS or (node.kind in SHARED_GATEWAYS and node.id in called)
    }


def analyze_compromise(graph: Graph, node_id: str) -> CompromiseResult:
    """Return shortest source-to-target paths along requests and needs from a compromised node."""
    nodes = {node.id: node for node in graph.nodes}
    if node_id not in nodes:
        raise ValueError("node_id does not match any node in the graph.")

    parents, possible = follow_requests(graph, node_id)
    gateways = tool_gateways(graph)
    depths: dict[str, int] = {}
    crosses_tool_gateway: dict[str, bool] = {}
    crosses_approval_step: dict[str, bool] = {}
    for target, parent in parents.items():
        kind = nodes[target].kind
        depths[target] = 0 if parent is None else depths[parent] + 1
        crosses_tool_gateway[target] = (
            parent is not None and crosses_tool_gateway[parent]
        ) or target in gateways
        crosses_approval_step[target] = (
            parent is not None and crosses_approval_step[parent]
        ) or kind == "archmorph_approval_step"

    reachable = []
    for target in sorted(parents, key=lambda item: (depths[item], item)):
        path, shortened = parent_path(target, parents)
        capability = lookup_terraform_type(nodes[target].kind)
        marks = [mark.name for mark in nodes[target].marks]
        sensitivity: Literal["sensitive", "not_sensitive", "unknown"]
        if "sensitive" in marks:
            sensitivity = "sensitive"
        elif capability is None:
            sensitivity = "unknown"
        elif capability.name in SENSITIVE_CAPABILITIES:
            sensitivity = "sensitive"
        else:
            sensitivity = "not_sensitive"
        reachable.append(
            ReachableNode(
                node_id=target,
                path=path,
                path_shortened=shortened,
                steps=depths[target],
                sensitivity=sensitivity,
                crosses_tool_gateway=crosses_tool_gateway[target],
                crosses_approval_step=crosses_approval_step[target],
                marks=marks,
            )
        )

    return CompromiseResult(reachable=reachable, possible=possible, limits=LIMITS)


@router.post("/compromise", response_model=CompromiseResult)
def compromise(request: CompromiseRequest) -> CompromiseResult:
    try:
        return analyze_compromise(request.graph, request.node_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
