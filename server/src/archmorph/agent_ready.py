from typing import Literal, NamedTuple, Self

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from archmorph.graph import Connection, Evidence, Graph, Node

Cloud = Literal["aws", "azure", "gcp"]
router = APIRouter(prefix="/api/morph", tags=["morph"])


class Part(NamedTuple):
    kind: str
    name: str
    reason: str
    risk: str
    control: str


PARTS = (
    Part(
        "archmorph_agent_runtime",
        "Agent runtime",
        "Run agents in a dedicated runtime with scoped actions.",
        "ASI01 Agent goal hijack",
        "Restrict the actions an agent can take after reading untrusted content.",
    ),
    Part(
        "archmorph_agent_identity",
        "Agent identity",
        "Give each agent its own accountable, least-privilege identity.",
        "ASI03 Identity and privilege abuse",
        "Use individually scoped, short-lived credentials.",
    ),
    Part(
        "archmorph_tool_gateway",
        "Tool gateway",
        "Enforce policy on narrow, typed tool access to selected resources.",
        "ASI02 Tool misuse",
        "Validate tool arguments and enforce authorization server-side.",
    ),
    Part(
        "archmorph_model_gateway",
        "Model gateway",
        "Apply policy and quotas to model access.",
        "ASI08 Cascading failures",
        "Enforce model quotas and isolate failures.",
    ),
    Part(
        "archmorph_code_execution",
        "Isolated code execution",
        "Run generated code in short-lived isolation with restricted outbound access.",
        "ASI05 Unexpected code execution",
        "Use an isolated sandbox with restricted network access.",
    ),
    Part(
        "archmorph_memory",
        "Agent memory",
        "Keep agent memory attributable, scoped, expiring and deletable.",
        "ASI06 Memory and context poisoning",
        "Record sources, separate tenants and allow review and deletion.",
    ),
    Part(
        "archmorph_approval_step",
        "Human approval step",
        "Require human approval of the exact action and target before writes.",
        "ASI09 Human-agent trust exploitation",
        "Show the actual action and target and bind approval to that action.",
    ),
    Part(
        "archmorph_tracing_limits",
        "Tracing and limits",
        "Trace decisions and calls; cap time, steps, tokens, cost and concurrency.",
        "ASI10 Rogue agents",
        "Monitor activity, enforce limits and provide an off switch.",
    ),
)


class Access(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    access: Literal["read", "write"]


class MorphRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: Graph
    cloud: Cloud
    access: list[Access] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_access(self) -> Self:
        _validate_access(self.graph, self.access)
        return self


class Assessment(BaseModel):
    present: list[str]
    missing: list[str]


class AddedPart(BaseModel):
    node_id: str
    part: str
    risk: str
    control: str


class MorphResult(BaseModel):
    graph: Graph
    added: list[AddedPart]


class AgentReadyResponse(MorphResult):
    assessment: Assessment


def _validate_access(graph: Graph, access: list[Access]) -> None:
    node_ids = {node.id for node in graph.nodes}
    seen: set[str] = set()
    for item in access:
        if item.node_id not in node_ids:
            raise ValueError("Access references an unknown node.")
        if item.node_id in seen:
            raise ValueError("Each node must have only one access mode.")
        seen.add(item.node_id)


def assess(graph: Graph, cloud: Cloud) -> Assessment:
    kinds = {node.kind for node in graph.nodes if node.provider == cloud}
    return Assessment(
        present=[part.kind for part in PARTS if part.kind in kinds],
        missing=[part.kind for part in PARTS if part.kind not in kinds],
    )


def morph(graph: Graph, cloud: Cloud, access: list[Access]) -> MorphResult:
    _validate_access(graph, access)
    control_kinds = {part.kind for part in PARTS}
    selected = {item.node_id for item in access}
    if any(node.id in selected and node.kind in control_kinds for node in graph.nodes):
        raise ValueError("Agent control components cannot be selected as tool targets.")
    result = graph.model_copy(deep=True)
    used_ids = {node.id for node in result.nodes} | {edge.id for edge in result.connections}
    added: list[AddedPart] = []
    parts: dict[str, Node] = {}

    def new_id(base: str) -> str:
        candidate = base
        suffix = 2
        while candidate in used_ids:
            candidate = f"{base}_{suffix}"
            suffix += 1
        used_ids.add(candidate)
        return candidate

    for part in PARTS:
        existing = sorted(
            (node for node in result.nodes if node.kind == part.kind and node.provider == cloud),
            key=lambda node: node.id,
        )
        if existing:
            parts[part.kind] = existing[0]
            continue
        node = Node(
            id=new_id(part.kind),
            name=part.name,
            kind=part.kind,
            provider=cloud,
            evidence=Evidence(source=part.reason, status="inferred"),
        )
        result.nodes.append(node)
        parts[part.kind] = node
        added.append(
            AddedPart(node_id=node.id, part=part.kind, risk=part.risk, control=part.control)
        )

    def connect(source: str, target: str, reason: str) -> None:
        if any(edge.source == source and edge.target == target for edge in result.connections):
            return
        result.connections.append(
            Connection(
                id=new_id(f"{source}_to_{target}"),
                source=source,
                target=target,
                evidence=Evidence(source=reason, status="inferred"),
            )
        )

    runtimes = [
        node.id
        for node in result.nodes
        if node.kind == "archmorph_agent_runtime" and node.provider == cloud
    ]
    for runtime in runtimes:
        for part in PARTS[1:]:
            if part.kind != "archmorph_approval_step":
                connect(runtime, parts[part.kind].id, part.reason)
    gateway = parts["archmorph_tool_gateway"].id
    approval = parts["archmorph_approval_step"].id
    requested = {item.node_id: item.access for item in access}
    gateways = {node.id for node in result.nodes if node.kind == "archmorph_tool_gateway"}
    approvals = {node.id for node in result.nodes if node.kind == "archmorph_approval_step"}
    node_kinds = {node.id: node.kind for node in result.nodes}

    def stale_access(edge: Connection) -> bool:
        if edge.evidence.status != "inferred":
            return False
        if (
            edge.source in gateways
            and edge.evidence.source == "Allow read access to the selected node."
        ):
            return requested.get(edge.target) != "read"
        if (
            edge.source in approvals
            and edge.evidence.source == "Allow write access to the selected node."
        ):
            return requested.get(edge.target) != "write"
        return (
            edge.source in gateways
            and edge.target in approvals
            and edge.evidence.source == "Route write actions through human approval."
            and "write" not in requested.values()
        )

    result.connections = [edge for edge in result.connections if not stale_access(edge)]
    for edge in result.connections:
        target_kind = node_kinds[edge.target]
        if (
            (
                edge.source in gateways
                and target_kind not in control_kinds
                and requested.get(edge.target) != "read"
            )
            or (
                edge.source in approvals
                and target_kind not in control_kinds
                and requested.get(edge.target) != "write"
            )
            or (
                edge.source in gateways
                and edge.target in approvals
                and "write" not in requested.values()
            )
        ):
            raise ValueError(
                "Existing dependencies bypass or exceed the requested access controls."
            )

    if any(item.access == "write" for item in access):
        connect(gateway, approval, "Route write actions through human approval.")
    for item in sorted(access, key=lambda item: item.node_id):
        source = gateway if item.access == "read" else approval
        connect(source, item.node_id, f"Allow {item.access} access to the selected node.")

    def reachable(start: str, target: str, blocked: str) -> bool:
        pending = [start]
        seen = {blocked}
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            if current == target:
                return True
            seen.add(current)
            pending.extend(edge.target for edge in result.connections if edge.source == current)
        return False

    all_runtimes = [node.id for node in result.nodes if node.kind == "archmorph_agent_runtime"]
    for runtime in all_runtimes:
        pending = [runtime]
        reachable_nodes: set[str] = set()
        while pending:
            current = pending.pop()
            if current in reachable_nodes:
                continue
            reachable_nodes.add(current)
            pending.extend(edge.target for edge in result.connections if edge.source == current)
        if any(
            node_id not in selected and node_kinds[node_id] not in control_kinds
            for node_id in reachable_nodes
        ):
            raise ValueError(
                "Existing dependencies bypass or exceed the requested access controls."
            )
        for item in access:
            if reachable(runtime, item.node_id, gateway) or (
                item.access == "write" and reachable(runtime, item.node_id, approval)
            ):
                raise ValueError("Existing dependencies bypass the required access controls.")

    return MorphResult(graph=result, added=added)


@router.post("/agent-ready", response_model=AgentReadyResponse)
def agent_ready_endpoint(request: MorphRequest) -> AgentReadyResponse:
    try:
        result = morph(request.graph, request.cloud, request.access)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return AgentReadyResponse(
        assessment=assess(request.graph, request.cloud), graph=result.graph, added=result.added
    )
