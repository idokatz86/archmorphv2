import os
from collections.abc import Mapping
from typing import Annotated, Any, cast

from mcp.server import MCPServer
from mcp.server.mcpserver.context import Context
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, InputRequiredResult, TextContent, Tool, ToolAnnotations
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError, WithJsonSchema
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

from archmorph.agent_features import FEATURES, run_feature, summarize_feature
from archmorph.agent_ready import Access, AgentReadyResponse, agent_ready, summarize
from archmorph.agent_ready import Cloud as AgentReadyCloud
from archmorph.capture import CaptureError, capture_terraform_with_warnings
from archmorph.capture_model import DescriptionRequest, DiagramRequest
from archmorph.catalog import Cloud
from archmorph.compare import compare_graphs
from archmorph.design import DesignNotes, DesignRequest
from archmorph.errors import VALIDATION_MESSAGES
from archmorph.graph import Graph, limit_message
from archmorph.models import ModelError
from archmorph.morph import MorphResult, morph_cloud
from archmorph.promises import PromiseRequest
from archmorph.repair import RepairRequest
from archmorph.ship import ship_graph
from archmorph.stress import Failure, analyze_failure
from archmorph.traffic import TrafficRequest


def _inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    definitions = schema.pop("$defs", {})

    def inline(value: Any) -> Any:
        if isinstance(value, dict):
            reference = value.get("$ref")
            if isinstance(reference, str) and reference.startswith("#/$defs/"):
                return inline(definitions[reference.rsplit("/", 1)[-1]])
            return {key: inline(item) for key, item in value.items() if key != "$defs"}
        if isinstance(value, list):
            return [inline(item) for item in value]
        return value

    return cast(dict[str, Any], inline(schema))


def _model_input(model: type[BaseModel]) -> Any:
    return WithJsonSchema(_inline_refs(model.model_json_schema()), mode="validation")


GraphInput = Annotated[Any, _model_input(Graph)]
FailureInput = Annotated[Any, _model_input(Failure)]
AccessInput = Annotated[Any, _model_input(Access)]
FilesInput = Annotated[
    Any,
    WithJsonSchema(
        {"type": "object", "additionalProperties": {"type": "string"}},
        mode="validation",
    ),
]
CloudInput = Annotated[
    Any,
    WithJsonSchema(TypeAdapter(Cloud).json_schema(), mode="validation"),
]
AgentReadyCloudInput = Annotated[
    Any,
    WithJsonSchema(TypeAdapter(AgentReadyCloud).json_schema(), mode="validation"),
]
NodeIdInput = Annotated[Any, WithJsonSchema({"type": "string"}, mode="validation")]
MultiplierInput = Annotated[
    Any, WithJsonSchema(TrafficRequest.model_json_schema()["properties"]["multiplier"])
]
_PROMISES_SCHEMA = _inline_refs(PromiseRequest.model_json_schema())["properties"]["promises"]
_PROMISES_SCHEMA["items"].pop("discriminator")  # its mapping points at removed definitions
PromisesInput = Annotated[Any, WithJsonSchema(_PROMISES_SCHEMA, mode="validation")]
PromiseIdInput = Annotated[
    Any, WithJsonSchema(RepairRequest.model_json_schema()["properties"]["promise_id"])
]
DiagramNameInput = Annotated[
    Any, WithJsonSchema(DiagramRequest.model_json_schema()["properties"]["name"])
]
DiagramDataInput = Annotated[
    Any, WithJsonSchema(DiagramRequest.model_json_schema()["properties"]["data"])
]
DescriptionInput = Annotated[
    Any, WithJsonSchema(DescriptionRequest.model_json_schema()["properties"]["text"])
]

_DESIGN_INPUTS = DesignRequest.model_json_schema()
DesignTextInput = Annotated[Any, WithJsonSchema(_DESIGN_INPUTS["properties"]["text"])]
DesignChangeInput = Annotated[Any, WithJsonSchema(_DESIGN_INPUTS["properties"]["change"])]
DesignNotesInput = Annotated[Any, _model_input(DesignNotes)]


class CaptureResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: Graph
    warnings: list[str]


CaptureToolResult = Annotated[CallToolResult, CaptureResult]


class DesignToolOutput(CaptureResult):
    design: DesignNotes


DesignToolResult = Annotated[CallToolResult, DesignToolOutput]

CAPTURE_OUTPUT = (
    " Pass structuredContent.graph unchanged to a graph input; warnings are listed separately "
    "in structuredContent.warnings."
)
GRAPH_HANDOFF = " Use structuredContent.graph from a capture or morph tool as the graph input."
MORPH_OUTPUT = " The updated graph is returned in structuredContent.graph."


class ArchmorphMCPServer(MCPServer[Any]):
    async def list_tools(self) -> list[Tool]:
        tools = await super().list_tools()
        for tool in tools:
            tool.input_schema = {**tool.input_schema, "additionalProperties": False}
        return tools

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None = None
    ) -> CallToolResult | InputRequiredResult:
        for tool in await self.list_tools():
            if tool.name == name:
                allowed = set(tool.input_schema.get("properties", {}))
                unknown = arguments.keys() - allowed
                if unknown:
                    return _error(
                        f"Unknown arguments: {', '.join(sorted(unknown))}. "
                        f"Allowed arguments: {', '.join(sorted(allowed))}."
                    )
                break
        return await super().call_tool(name, arguments, context)


server = ArchmorphMCPServer("Archmorph", version="0.1.0")

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
READ_ONLY_EXTERNAL = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)


def _result(summary: str, data: dict[str, Any]) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(text=summary)],
        structured_content=data,
    )


def _capture_result(summary: str, graph: Graph, warnings: list[str]) -> CaptureToolResult:
    warning_label = "warning" if len(warnings) == 1 else "warnings"
    preview = f": {'; '.join(warnings[:3])}" if warnings else "."
    return _result(
        f"{summary} {len(warnings)} {warning_label}{preview}",
        CaptureResult(graph=graph, warnings=warnings).model_dump(mode="json"),
    )


def _error(message: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(text=message)], is_error=True)


def _allowed_hosts() -> list[str]:
    configured = os.environ.get("MCP_ALLOWED_HOSTS")
    if configured is None:
        return ["localhost:*", "127.0.0.1:*", "[::1]:*"]
    return [host.strip() for host in configured.split(",") if host.strip()]


@server.tool(
    name="capture_terraform",
    title="Capture Terraform",
    description=(
        "Use when Terraform files need to become an Archmorph graph. "
        "Do not use for diagrams, repositories, deployment, or Terraform execution."
        + CAPTURE_OUTPUT
    ),
    annotations=READ_ONLY,
)
def capture_terraform_tool(files: FilesInput) -> CaptureToolResult:
    if not isinstance(files, Mapping) or any(
        not isinstance(name, str) or not isinstance(text, str) for name, text in files.items()
    ):
        return _error("Provide files as an object mapping relative .tf paths to Terraform text.")
    try:
        graph, warnings = capture_terraform_with_warnings(cast(dict[str, str], files))
    except CaptureError as exc:
        return _error(f"{exc}. Correct the Terraform files and retry.")
    except Exception:
        return _error("Terraform capture failed. Check the files and retry.")
    return _capture_result(
        f"Captured {len(graph.nodes)} resources and {len(graph.connections)} dependencies.",
        graph,
        warnings,
    )


@server.tool(
    name="move_to_cloud",
    title="Move to a cloud",
    description=(
        "Use when an existing graph should be mapped to AWS, Azure, or GCP. "
        "Do not use when asking to deploy resources or change infrastructure."
        + GRAPH_HANDOFF
        + MORPH_OUTPUT
    ),
    annotations=READ_ONLY,
)
def move_to_cloud_tool(
    graph: GraphInput, target_cloud: CloudInput
) -> Annotated[CallToolResult, MorphResult]:
    try:
        graph = Graph.model_validate(graph)
        target_cloud = TypeAdapter(Cloud).validate_python(target_cloud)
        result = morph_cloud(graph, target_cloud)
    except ValidationError as exc:
        return _error(
            limit_message(exc)
            or "Provide a valid graph and target_cloud set to aws, azure, or gcp."
        )
    except Exception:
        return _error("Cloud mapping failed. Check the graph and target cloud, then retry.")
    data = result.model_dump(mode="json")
    return _result(
        f"Mapped {len(result.graph.nodes)} resources to {target_cloud}; "
        f"{result.report.totals['unsupported']} have no supported mapping.",
        data,
    )


@server.tool(
    name="make_agent_ready",
    title="Make agent-ready",
    description=(
        "Use when an architecture graph needs agent identity, tool routing, approvals, and runtime "
        "controls. Do not use for a live security assessment or deployment."
        + GRAPH_HANDOFF
        + MORPH_OUTPUT
    ),
    annotations=READ_ONLY,
)
def make_agent_ready_tool(
    graph: GraphInput,
    cloud: AgentReadyCloudInput,
    access: list[AccessInput] | None = None,
) -> Annotated[CallToolResult, AgentReadyResponse]:
    try:
        graph = Graph.model_validate(graph)
        cloud = TypeAdapter(AgentReadyCloud).validate_python(cloud)
        access = TypeAdapter(list[Access]).validate_python(access or [])
        result = agent_ready(graph, cloud, access or [])
    except ValidationError as exc:
        return _error(
            limit_message(exc)
            or "Provide a valid graph, cloud set to aws, azure, or gcp, and access targets "
            "with node_id and read or write access."
        )
    except ValueError as exc:
        return _error(
            f"Cannot make this graph agent-ready: {exc}. Check the graph and access targets."
        )
    except Exception:
        return _error("Agent-ready design failed. Check the graph and access targets, then retry.")
    data = result.model_dump(mode="json")
    return _result(
        summarize(result),
        data,
    )


@server.tool(
    name="test_failure",
    title="Test a failure",
    description=(
        "Use when calculating the impact of a node, zone, or region failure in a graph. "
        "Do not use for penetration testing or exploit attempts." + GRAPH_HANDOFF
    ),
    annotations=READ_ONLY,
)
def test_failure_tool(graph: GraphInput, failure: FailureInput) -> CallToolResult:
    try:
        graph = Graph.model_validate(graph)
        failure = Failure.model_validate(failure)
        result = analyze_failure(graph, failure)
    except ValidationError as exc:
        return _error(
            limit_message(exc)
            or "Provide a valid graph and a failure with type node, zone, or region "
            "and a non-blank value."
        )
    except ValueError as exc:
        return _error(
            f"Cannot calculate this failure: {exc}. Check the failure value against the graph."
        )
    except Exception:
        return _error(
            "Failure analysis could not complete. Check the graph and failure, then retry."
        )
    data = result.model_dump(mode="json")
    return _result(
        f"Failure affects {result.affected_count} of {result.total} resources; "
        f"cannot tell for {len(result.unknown)}, because of an unknown location or link.",
        data,
    )


@server.tool(
    name="compare_graphs",
    title="Compare graphs",
    description=(
        "Use when comparing two architecture graphs and reporting their differences. "
        "Do not use when the user asks to modify or deploy either graph. "
        "Pass structuredContent.graph from each result as before and after."
    ),
    annotations=READ_ONLY,
)
def compare_graphs_tool(before: GraphInput, after: GraphInput) -> CallToolResult:
    try:
        before = Graph.model_validate(before)
        after = Graph.model_validate(after)
        result = compare_graphs(before, after)
    except ValidationError as exc:
        return _error(
            limit_message(exc)
            or "Provide valid before and after graphs with unique IDs and valid connections."
        )
    except Exception:
        return _error("Graph comparison failed. Check both graphs and retry.")
    data = result.model_dump(mode="json")
    return _result(
        f"Compared graphs: {len(result.nodes.added)} resources added, "
        f"{len(result.nodes.removed)} removed, and {len(result.nodes.changed)} changed.",
        data,
    )


@server.tool(
    name="export_terraform",
    title="Export Terraform",
    description=(
        "Use when a graph needs Terraform starting-point files and a decision record. "
        "Do not use to validate, apply, or deploy Terraform." + GRAPH_HANDOFF
    ),
    annotations=READ_ONLY,
)
def export_terraform_tool(graph: GraphInput) -> CallToolResult:
    try:
        graph = Graph.model_validate(graph)
        result = ship_graph(graph)
    except ValidationError as exc:
        return _error(
            limit_message(exc) or "Provide a valid graph with unique IDs and valid connections."
        )
    except Exception:
        return _error("Terraform export failed. Check the graph and retry.")
    return _result(result.message, result.model_dump(mode="json"))


def _feature_result(name: str, data: dict[str, Any]) -> CallToolResult:
    try:
        output = run_feature(name, data)
        if name in {"capture_diagram", "capture_description"}:
            warnings = output.pop("warnings")
            graph = Graph.model_validate(output)
            return _capture_result(
                f"AI reading found {len(graph.nodes)} resources; check the result.",
                graph,
                warnings,
            )
        summary = summarize_feature(name, output)
        if name == "design_system":
            graph_keys = ("nodes", "connections")
            output = {
                "graph": {key: output[key] for key in graph_keys},
                "warnings": output["warnings"],
                "design": output["design"],
            }
        return _result(summary, output)
    except ValidationError as exc:
        if message := limit_message(exc):
            return _error(message)
        error = exc.errors(include_url=False)[0]
        field = ".".join(str(part) for part in error["loc"])[:200] or "input"
        return _error(f"{field}: {VALIDATION_MESSAGES.get(error['type'], 'Invalid value.')}")
    except ModelError as exc:
        return _error(exc.detail)
    except ValueError as exc:
        return _error(str(exc))
    except Exception:
        return _error(f"{name} could not complete. Check the input and retry.")


@server.tool(
    name="test_compromise",
    title="Test compromise",
    description=FEATURES["test_compromise"][0] + GRAPH_HANDOFF,
    annotations=READ_ONLY,
)
async def test_compromise_tool(graph: GraphInput, node_id: NodeIdInput) -> CallToolResult:
    return await run_in_threadpool(
        _feature_result, "test_compromise", {"graph": graph, "node_id": node_id}
    )


@server.tool(
    name="test_traffic",
    title="Test traffic",
    description=FEATURES["test_traffic"][0] + GRAPH_HANDOFF,
    annotations=READ_ONLY,
)
async def test_traffic_tool(
    graph: GraphInput, node_id: NodeIdInput, multiplier: MultiplierInput
) -> CallToolResult:
    return await run_in_threadpool(
        _feature_result,
        "test_traffic",
        {"graph": graph, "node_id": node_id, "multiplier": multiplier},
    )


@server.tool(
    name="check_promises",
    title="Check promises",
    description=FEATURES["check_promises"][0] + GRAPH_HANDOFF,
    annotations=READ_ONLY,
)
async def check_promises_tool(graph: GraphInput, promises: PromisesInput) -> CallToolResult:
    return await run_in_threadpool(
        _feature_result, "check_promises", {"graph": graph, "promises": promises}
    )


@server.tool(
    name="repair_promise",
    title="Repair promise",
    description=FEATURES["repair_promise"][0] + GRAPH_HANDOFF,
    annotations=READ_ONLY,
)
async def repair_promise_tool(
    graph: GraphInput, promises: PromisesInput, promise_id: PromiseIdInput
) -> CallToolResult:
    return await run_in_threadpool(
        _feature_result,
        "repair_promise",
        {"graph": graph, "promises": promises, "promise_id": promise_id},
    )


@server.tool(
    name="capture_diagram",
    title="Capture diagram",
    description=FEATURES["capture_diagram"][0] + CAPTURE_OUTPUT,
    annotations=READ_ONLY_EXTERNAL,
)
async def capture_diagram_tool(name: DiagramNameInput, data: DiagramDataInput) -> CaptureToolResult:
    return await run_in_threadpool(_feature_result, "capture_diagram", {"name": name, "data": data})


@server.tool(
    name="capture_description",
    title="Capture description",
    description=FEATURES["capture_description"][0] + CAPTURE_OUTPUT,
    annotations=READ_ONLY_EXTERNAL,
)
async def capture_description_tool(text: DescriptionInput) -> CaptureToolResult:
    return await run_in_threadpool(_feature_result, "capture_description", {"text": text})


@server.tool(
    name="design_system",
    title="Design system",
    description=FEATURES["design_system"][0]
    + CAPTURE_OUTPUT
    + " To change the design, pass structuredContent.graph as current and structuredContent.design "
    "as notes.",
    annotations=READ_ONLY_EXTERNAL,
)
async def design_system_tool(
    text: DesignTextInput,
    change: DesignChangeInput = "",
    current: GraphInput = None,
    notes: DesignNotesInput = None,
) -> DesignToolResult:
    data = {"text": text, "change": change, "current": current, "notes": notes}
    return await run_in_threadpool(_feature_result, "design_system", data)


def create_mcp_app() -> Starlette:
    app = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        transport_security=TransportSecuritySettings(
            allowed_hosts=_allowed_hosts(),
            allowed_origins=[],
        ),
    )
    route = cast(Route, app.routes[0])
    app.routes.append(Route("/mcp/", endpoint=route.endpoint))
    return app
