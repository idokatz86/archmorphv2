from typing import Literal, NamedTuple, Self

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from archmorph.catalog import TERRAFORM_PREFIXES
from archmorph.compromise import AGENT_RUNTIMES, tool_gateways
from archmorph.graph import Connection, Evidence, Graph, LinkKind, Node, check_size, link_id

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
        "Human approval",
        "A person approves the exact action and target before an agent changes anything.",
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


class Product(NamedTuple):
    """A product that is added to provide one or more parts. The first one is its main job."""

    kind: str
    name: str
    provides: dict[str, str]


# What each cloud offers today. The facts come from the building blocks in patterns.json, where
# each one is proven by a vendor page.
NEW_PRODUCTS: dict[Cloud, tuple[Product, ...]] = {
    "aws": (
        Product(
            "aws_bedrockagentcore_agent_runtime",
            "Agent workspace",
            {
                "archmorph_agent_runtime": "Runs the agents of each team.",
                "archmorph_code_execution": "Runs generated code in isolated microVM sessions.",
            },
        ),
        Product(
            "aws_iam_role",
            "Agent permissions",
            {"archmorph_agent_identity": "Gives each agent its own role with few rights."},
        ),
        Product(
            "aws_bedrockagentcore_gateway",
            "Agent gateway",
            {
                "archmorph_tool_gateway": "Checks who calls and allows approved tools only.",
                "archmorph_model_gateway": "Governs the calls to AI models too.",
            },
        ),
        Product(
            "aws_bedrockagentcore_memory",
            "Agent memory",
            {"archmorph_memory": "Keeps what agents should remember. Set when it expires."},
        ),
        Product(
            "aws_cloudwatch_log_group",
            "Agent traces",
            {"archmorph_tracing_limits": "Collects what agents did. Set limits and an off switch."},
        ),
    ),
    "azure": (
        Product(
            "azurerm_cognitive_account_project",
            "Agent workspace",
            {
                "archmorph_agent_runtime": "Runs released versions of the agents of each team.",
                "archmorph_code_execution": "Runs generated code in a sandbox for each session.",
            },
        ),
        Product(
            "archmorph_agent_identity",
            "Agent identity",
            {"archmorph_agent_identity": "Gives each agent its own identity with few rights."},
        ),
        Product(
            "azurerm_api_management",
            "Agent gateway",
            {
                "archmorph_tool_gateway": "Checks who calls and allows approved tools only.",
                "archmorph_model_gateway": "Can limit what agents spend on AI models too.",
            },
        ),
        Product(
            "azurerm_cosmosdb_account",
            "Agent memory",
            {"archmorph_memory": "Keeps conversations. Set an owner and when they are deleted."},
        ),
        Product(
            "azurerm_application_insights",
            "Agent traces",
            {"archmorph_tracing_limits": "Collects what agents did. Set limits and an off switch."},
        ),
    ),
    "gcp": (
        Product(
            "google_vertex_ai_reasoning_engine",
            "Agent workspace",
            {
                "archmorph_agent_runtime": "Runs the agents of each team.",
                "archmorph_agent_identity": "Gives each agent runtime its own identity.",
                "archmorph_code_execution": "Runs generated code in isolated sandboxes.",
                "archmorph_memory": "Keeps conversations in Sessions. Delete them in time.",
            },
        ),
        Product(
            "google_network_services_agent_gateway",
            "Agent gateway",
            {
                "archmorph_tool_gateway": "Lets agents use approved tools only.",
                "archmorph_model_gateway": "Governs the calls to AI models too.",
            },
        ),
        Product(
            "google_logging_project_bucket_config",
            "Agent traces",
            {"archmorph_tracing_limits": "Keeps what agents did. Set limits and an off switch."},
        ),
    ),
}
# A Foundry project lives in an account.
FOUNDRY_ACCOUNT, FOUNDRY_PROJECT = "azurerm_cognitive_account", "azurerm_cognitive_account_project"
APPROVAL_WITH: dict[Cloud, str] = {
    "aws": "AWS Step Functions can hold the action until they answer.",
    "azure": "Agents in Foundry can pause until they answer.",
    "gcp": "Google Cloud Workflows can hold the action until they answer.",
}
ACCESS_REASONS = {mode: f"Allow {mode} access to the selected node." for mode in ("read", "write")}
PROVIDES = {
    product.kind: product.provides
    for products in NEW_PRODUCTS.values()
    for product in products
    if product.kind not in CONTROL_KINDS
}
# These are used for other things too, so they count only when an agent runtime uses them.
SHARED = {
    "aws_iam_role",
    "aws_cloudwatch_log_group",
    "azurerm_cosmosdb_account",
    "azurerm_application_insights",
    "google_logging_project_bucket_config",
}
RUNTIME = "archmorph_agent_runtime"
IDENTITY = "archmorph_agent_identity"
GATEWAY = "archmorph_tool_gateway"
APPROVAL = "archmorph_approval_step"
MEMORY = "archmorph_memory"
TRACING = "archmorph_tracing_limits"


def _roles(graph: Graph) -> dict[str, dict[str, str]]:
    """Map each node that provides parts to those parts, with how it provides them."""
    gateways = tool_gateways(graph)
    runtimes = {node.id for node in graph.nodes if node.kind in AGENT_RUNTIMES}
    used = {edge.target for edge in graph.connections if edge.source in runtimes}
    roles = {
        node.id: {node.kind: "Already in your design."}
        for node in graph.nodes
        if node.kind in CONTROL_KINDS
    }
    for node in graph.nodes:
        provides = PROVIDES.get(node.kind)
        if (
            provides is None
            or node.provider == "other"
            or not node.kind.startswith(TERRAFORM_PREFIXES[node.provider])
            or (GATEWAY in provides and node.id not in gateways)
            or (node.kind in SHARED and node.id not in used)
        ):
            continue
        roles[node.id] = provides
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


class CoveredPart(BaseModel):
    part: str
    name: str
    node_id: str
    reason: str


class MorphResult(BaseModel):
    graph: Graph
    added: list[AddedPart]
    covered: list[CoveredPart] = Field(
        description="What agents need that no part of its own was added for, with the part that "
        "provides it."
    )
    can_use: list[str] = Field(description="IDs of the parts that access can be given to.")
    already_reached: list[str] = Field(
        description="IDs of the parts that agents reach through links that were there before, so "
        "also when access does not name them."
    )
    stays_linked: list[str] = Field(
        description="IDs of the parts that agents would still reach if access named nothing."
    )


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
    kinds = {
        kind for node in graph.nodes if node.provider == cloud for kind in roles.get(node.id, {})
    }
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
            roles.get(edge.source, {}).keys() & {GATEWAY, APPROVAL}
            and edge.target not in roles
            and (
                edge.source not in products
                or edge.target in selected
                or edge.evidence.source in ACCESS_REASONS.values()
            )
        )
    ]
    used_ids = {node.id for node in result.nodes} | {edge.id for edge in result.connections}
    added: list[AddedPart] = []
    by_kind = {part.kind: part for part in PARTS}
    in_cloud = sorted(
        (node for node in result.nodes if node.provider == cloud), key=lambda node: node.id
    )
    parts: dict[str, Node] = {}
    for node in in_cloud:
        for kind in roles.get(node.id, {}):
            parts.setdefault(kind, node)
    # In a design that is drawn in areas, new parts go where the agents are.
    area = None
    if any(node.area for node in result.nodes):
        area = (parts[RUNTIME].area if RUNTIME in parts else None) or "Agent platform"

    def new_id(base: str) -> str:
        candidate = link_id(base)
        suffix = 2
        while candidate in used_ids:
            candidate = link_id(f"{base}_{suffix}")
            suffix += 1
        used_ids.add(candidate)
        return candidate

    def connect(source: str, target: str, kind: LinkKind, reason: str) -> None:
        if any(edge.source == source and edge.target == target for edge in result.connections):
            return
        result.connections.append(
            Connection(
                id=new_id(f"{source}_to_{target}"),
                source=source,
                target=target,
                kind=kind,
                kind_status="proposed",
                evidence=Evidence(source=reason, status="proposed"),
            )
        )

    def add(kind: str, name: str, reason: str, part: Part) -> Node:
        node = Node(
            id=new_id(kind),
            name=name,
            kind=kind,
            provider=cloud,
            area=area,
            evidence=Evidence(source=reason, status="proposed"),
        )
        result.nodes.append(node)
        added.append(
            AddedPart(node_id=node.id, part=part.kind, risk=part.risk, control=part.control)
        )
        return node

    for product in NEW_PRODUCTS[cloud]:
        main = next(iter(product.provides))
        missing = [kind for kind in product.provides if kind not in parts]
        if main in parts:
            # Another part does the main job, so what is still missing gets a part of its own.
            for kind in missing:
                part = by_kind[kind]
                parts[kind] = add(kind, part.name, part.reason, part)
                roles[parts[kind].id] = {kind: part.reason}
            continue
        # The traces of agents belong with the traces of the rest.
        there = [node for node in in_cloud if node.kind == product.kind and main == TRACING]
        node = (
            there[0]
            if there
            else add(product.kind, product.name, product.provides[main], by_kind[main])
        )
        roles[node.id] = product.provides
        if node.kind not in CONTROL_KINDS:
            products.add(node.id)
        parts |= dict.fromkeys(missing, node)
        if node.kind == FOUNDRY_PROJECT:
            accounts = [item for item in in_cloud if item.kind == FOUNDRY_ACCOUNT]
            account = (
                accounts[0]
                if accounts
                else add(
                    FOUNDRY_ACCOUNT,
                    "Shared AI platform",
                    "Holds the workspaces and the AI models, with their rules.",
                    by_kind[main],
                )
            )
            connect(node.id, account.id, "needs", "The workspace is part of this platform.")
    if APPROVAL not in parts:
        part = by_kind[APPROVAL]
        reason = f"{part.reason} {APPROVAL_WITH[cloud]}"
        parts[APPROVAL] = add(APPROVAL, part.name, reason, part)
        roles[parts[APPROVAL].id] = {APPROVAL: reason}

    runtimes = [
        node.id
        for node in result.nodes
        if RUNTIME in roles.get(node.id, {}) and node.provider == cloud
    ]
    # Each runtime has an identity and a memory of its own, never those of another one.
    has = {runtime: set(roles[runtime]) for runtime in runtimes}
    every_runtime = {node_id for node_id, provides in roles.items() if RUNTIME in provides}
    owned: set[str] = set()
    for edge in graph.connections:
        if edge.source in every_runtime and edge.target not in every_runtime:
            owned.add(edge.target)
            if edge.source in has:
                has[edge.source] |= roles.get(edge.target, {}).keys()
    for runtime in runtimes:
        for part in PARTS[1:]:
            target = parts[part.kind].id
            # Access is given at one gateway, so every runtime must get there.
            if part.kind in has[runtime] and not (part.kind == GATEWAY and access):
                continue
            if target in runtimes:
                # Another runtime does this for its own agents only.
                target = add(part.kind, part.name, part.reason, part).id
                roles[target] = {part.kind: part.reason}
            if part.kind in {IDENTITY, MEMORY} and target in owned:
                own = next(
                    (p for p in NEW_PRODUCTS[cloud] if next(iter(p.provides)) == part.kind),
                    Product(part.kind, part.name, {part.kind: part.reason}),
                )
                target = add(own.kind, own.name, own.provides[part.kind], part).id
                roles[target] = own.provides
                if own.kind not in CONTROL_KINDS:
                    products.add(target)
            if part.kind != APPROVAL:
                owned.add(target)
                link: LinkKind = "needs" if part.kind == IDENTITY else "sends_to"
                connect(runtime, target, link, part.reason)
    gateway = parts[GATEWAY].id
    approval = parts[APPROVAL].id
    requested = {item.node_id: item.access for item in access}

    connect(gateway, approval, "sends_to", "Route write actions through human approval.")
    for item in sorted(access, key=lambda item: item.node_id):
        source = gateway if item.access == "read" else approval
        connect(source, item.node_id, "sends_to", ACCESS_REASONS[item.access])

    adjacency: dict[str, list[str]] = {node.id: [] for node in result.nodes}
    for edge in result.connections:
        adjacency[edge.source].append(edge.target)
    # Our own runtime may reach only the selected nodes and products. A product keeps the other
    # links of its design, but every path to a selected node must still pass the controls. The
    # dependencies of a selected node belong to the application, so the walk stops there.
    pending = [
        (node.id, False, False, node.kind in CONTROL_KINDS)
        for node in result.nodes
        if RUNTIME in roles.get(node.id, {})
    ]
    seen: set[tuple[str, bool, bool, bool]] = set()
    while pending:
        node_id, through_gateway, through_approval, only_selected = pending.pop()
        provides = roles.get(node_id, {})
        through_gateway |= GATEWAY in provides
        through_approval |= APPROVAL in provides
        state = (node_id, through_gateway, through_approval, only_selected)
        if state in seen:
            continue
        seen.add(state)
        if node_id in requested:
            if not through_gateway or (requested[node_id] == "write" and not through_approval):
                raise ValueError("Existing dependencies bypass the required access controls.")
            continue
        if not provides and only_selected:
            raise ValueError("Existing dependencies bypass the required access controls.")
        elif node_id in products:
            only_selected = False
        pending.extend(
            (target, through_gateway, through_approval, only_selected)
            for target in adjacency[node_id]
        )

    check_size(result)
    has_own_part = {(item.node_id, item.part) for item in added}
    covered = [
        CoveredPart(
            part=part.kind,
            name=part.name,
            node_id=parts[part.kind].id,
            reason=roles[parts[part.kind].id][part.kind],
        )
        for part in PARTS
        if (parts[part.kind].id, part.kind) not in has_own_part
    ]
    ours = [node.id for node in graph.nodes if node.id not in roles]
    # What agents reach goes on behind a chosen part, but not to the network that a part is in.
    reached = set(runtimes)
    ahead = list(runtimes)
    follows: dict[str, list[str]] = {}
    for edge in result.connections:
        if edge.kind in {"needs", "sends_to"}:
            follows.setdefault(edge.source, []).append(edge.target)
    while ahead:
        new = set(follows.get(ahead.pop(), [])) - reached
        reached |= new
        ahead.extend(new)
    already_reached = [n for n in ours if n in reached and n not in requested]
    stays_linked = already_reached
    if access:
        try:
            stays_linked = morph(graph, cloud, []).stays_linked
        except ValueError:
            stays_linked = []
    # Access to a part that agents reach around the gateway would be refused.
    around = {node_id for node_id, through_gateway, *_ in seen if not through_gateway}
    return MorphResult(
        graph=result,
        added=added,
        covered=covered,
        can_use=[node_id for node_id in ours if node_id not in around],
        already_reached=already_reached,
        stays_linked=stays_linked,
    )


def agent_ready(graph: Graph, cloud: Cloud, access: list[Access]) -> AgentReadyResponse:
    result = morph(graph, cloud, access)
    return AgentReadyResponse(assessment=assess(graph, cloud), **dict(result))


def summarize(result: MorphResult) -> str:
    names = {node.id: node.name for node in result.graph.nodes}
    new = ", ".join(names[item.node_id] for item in result.added)
    covered = "; ".join(f"{item.name}: {names[item.node_id]}" for item in result.covered)
    before = ", ".join(names[node_id] for node_id in result.already_reached[:10])
    more = len(result.already_reached) - 10
    return " ".join(
        [
            f"Added {len(result.added)} {'part' if len(result.added) == 1 else 'parts'}: {new}."
            if new
            else "No parts were added.",
            *([f"Covered by another part: {covered}."] if covered else []),
            "Agents can use what access names, through the gateway.",
            *([f"Links that were there before also let them reach: {before}."] if before else []),
            *([f"And {more} more."] if more > 0 else []),
        ]
    )


@router.post("/agent-ready", response_model=AgentReadyResponse)
def agent_ready_endpoint(request: MorphRequest) -> AgentReadyResponse:
    try:
        return agent_ready(request.graph, request.cloud, request.access)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
