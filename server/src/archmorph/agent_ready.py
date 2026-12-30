from typing import Literal, NamedTuple, Self

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from archmorph.catalog import TERRAFORM_PREFIXES
from archmorph.compromise import AGENT_RUNTIMES, SHARED_GATEWAYS, TOOL_GATEWAYS, tool_gateways
from archmorph.graph import Connection, Evidence, Graph, Node, check_size, link_id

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


CONTROL_KINDS = {part.kind for part in PARTS}
ACCESS_REASONS = {mode: f"Allow {mode} access to the selected node." for mode in ("read", "write")}
ACCESS_EVIDENCE = {(reason, "inferred") for reason in ACCESS_REASONS.values()}
# The products that provide a part in their own cloud. Each row is one match.
PRODUCTS = {
    **dict.fromkeys(AGENT_RUNTIMES - CONTROL_KINDS, "archmorph_agent_runtime"),
    **dict.fromkeys((TOOL_GATEWAYS | SHARED_GATEWAYS) - CONTROL_KINDS, "archmorph_tool_gateway"),
    "aws_bedrockagentcore_memory": "archmorph_memory",
}


def _roles(graph: Graph) -> dict[str, str]:
    """Map each node that provides a part to that part's kind."""
    gateways = tool_gateways(graph)
    roles = {node.id: node.kind for node in graph.nodes if node.kind in CONTROL_KINDS}
    for node in graph.nodes:
        part = PRODUCTS.get(node.kind)
        if (
            part is None
            or node.provider == "other"
            or not node.kind.startswith(TERRAFORM_PREFIXES[node.provider])
            or (part == "archmorph_tool_gateway" and node.id not in gateways)
        ):
            continue
        roles[node.id] = part
    return roles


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
    roles = _roles(graph)
    kinds = {roles[node.id] for node in graph.nodes if node.provider == cloud and node.id in roles}
    return Assessment(
        present=[part.kind for part in PARTS if part.kind in kinds],
        missing=[part.kind for part in PARTS if part.kind not in kinds],
    )


def morph(graph: Graph, cloud: Cloud, access: list[Access]) -> MorphResult:
    _validate_access(graph, access)
    roles = _roles(graph)
    selected = {item.node_id for item in access}
    if selected & roles.keys():
        raise ValueError("Agent control components cannot be selected as tool targets.")
    result = graph.model_copy(deep=True)
    node_kinds = {node.id: node.kind for node in result.nodes}
    products = {node_id for node_id in roles if node_kinds[node_id] not in CONTROL_KINDS}
    # Links from our own parts are rebuilt from the request. A product keeps the links of its
    # design, except those to the selected nodes and the access links that morph added before.
    result.connections = [
        edge
        for edge in result.connections
        if not (
            roles.get(edge.source) in {"archmorph_tool_gateway", "archmorph_approval_step"}
            and edge.target not in roles
            and (
                edge.source not in products
                or edge.target in selected
                or (edge.evidence.source, edge.evidence.status) in ACCESS_EVIDENCE
            )
        )
    ]
    used_ids = {node.id for node in result.nodes} | {edge.id for edge in result.connections}
    added: list[AddedPart] = []
    parts: dict[str, Node] = {}

    def new_id(base: str) -> str:
        candidate = link_id(base)
        suffix = 2
        while candidate in used_ids:
            candidate = link_id(f"{base}_{suffix}")
            suffix += 1
        used_ids.add(candidate)
        return candidate

    for part in PARTS:
        existing = sorted(
            (
                node
                for node in result.nodes
                if roles.get(node.id) == part.kind and node.provider == cloud
            ),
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
        roles[node.id] = part.kind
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
        if roles.get(node.id) == "archmorph_agent_runtime" and node.provider == cloud
    ]
    for runtime in runtimes:
        for part in PARTS[1:]:
            if part.kind != "archmorph_approval_step":
                connect(runtime, parts[part.kind].id, part.reason)
    gateway = parts["archmorph_tool_gateway"].id
    approval = parts["archmorph_approval_step"].id
    requested = {item.node_id: item.access for item in access}

    if any(item.access == "write" for item in access):
        connect(gateway, approval, "Route write actions through human approval.")
    for item in sorted(access, key=lambda item: item.node_id):
        source = gateway if item.access == "read" else approval
        connect(source, item.node_id, ACCESS_REASONS[item.access])

    adjacency: dict[str, list[str]] = {node.id: [] for node in result.nodes}
    for edge in result.connections:
        adjacency[edge.source].append(edge.target)
    # Our own runtime may reach only the selected nodes and products. A product keeps the other
    # links of its design, but every path to a selected node must still pass the controls. The
    # dependencies of a selected node belong to the application, so the walk stops there.
    pending = [
        (node.id, False, False, node.kind in CONTROL_KINDS)
        for node in result.nodes
        if roles.get(node.id) == "archmorph_agent_runtime"
    ]
    seen: set[tuple[str, bool, bool, bool]] = set()
    while pending:
        node_id, through_gateway, through_approval, only_selected = pending.pop()
        role = roles.get(node_id)
        through_gateway |= role == "archmorph_tool_gateway"
        through_approval |= role == "archmorph_approval_step"
        state = (node_id, through_gateway, through_approval, only_selected)
        if state in seen:
            continue
        seen.add(state)
        if node_id in requested:
            if not through_gateway or (requested[node_id] == "write" and not through_approval):
                raise ValueError("Existing dependencies bypass the required access controls.")
            continue
        if role is None and only_selected:
            raise ValueError("Existing dependencies bypass the required access controls.")
        elif node_id in products:
            only_selected = False
        pending.extend(
            (target, through_gateway, through_approval, only_selected)
            for target in adjacency[node_id]
        )

    check_size(result)
    return MorphResult(graph=result, added=added)


def agent_ready(graph: Graph, cloud: Cloud, access: list[Access]) -> AgentReadyResponse:
    result = morph(graph, cloud, access)
    return AgentReadyResponse(
        assessment=assess(graph, cloud), graph=result.graph, added=result.added
    )


@router.post("/agent-ready", response_model=AgentReadyResponse)
def agent_ready_endpoint(request: MorphRequest) -> AgentReadyResponse:
    try:
        return agent_ready(request.graph, request.cloud, request.access)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
