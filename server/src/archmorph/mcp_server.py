import os
from collections.abc import Mapping
from typing import Annotated, Any, cast

from mcp.server import MCPServer
from mcp.server.mcpserver.context import Context
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, InputRequiredResult, TextContent, Tool, ToolAnnotations
from pydantic import BaseModel, TypeAdapter, ValidationError, WithJsonSchema
from starlette.applications import Starlette
from starlette.routing import Route

from archmorph.agent_ready import Access, agent_ready
from archmorph.agent_ready import Cloud as AgentReadyCloud
from archmorph.capture import CaptureError, capture_terraform_with_warnings
from archmorph.catalog import Cloud
from archmorph.compare import compare_graphs
from archmorph.graph import Graph
from archmorph.morph import morph_cloud
from archmorph.ship import ship_graph
from archmorph.stress import Failure, analyze_failure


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


def _result(summary: str, data: dict[str, Any]) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(text=summary)],
        structured_content=data,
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
    ),
    annotations=READ_ONLY,
)
def capture_terraform_tool(files: FilesInput) -> CallToolResult:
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
    data = {**graph.model_dump(mode="json"), "warnings": warnings}
    return _result(
        f"Captured {len(graph.nodes)} resources and {len(graph.connections)} dependencies.",
        data,
    )


@server.tool(
    name="move_to_cloud",
    title="Move to a cloud",
    description=(
        "Use when an existing graph should be mapped to AWS, Azure, or GCP. "
        "Do not use when asking to deploy resources or change infrastructure."
    ),
    annotations=READ_ONLY,
)
def move_to_cloud_tool(graph: GraphInput, target_cloud: CloudInput) -> CallToolResult:
    try:
        graph = Graph.model_validate(graph)
        target_cloud = TypeAdapter(Cloud).validate_python(target_cloud)
        result = morph_cloud(graph, target_cloud)
    except ValidationError:
        return _error("Provide a valid graph and target_cloud set to aws, azure, or gcp.")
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
    ),
    annotations=READ_ONLY,
)
def make_agent_ready_tool(
    graph: GraphInput,
    cloud: AgentReadyCloudInput,
    access: list[AccessInput] | None = None,
) -> CallToolResult:
    try:
        graph = Graph.model_validate(graph)
        cloud = TypeAdapter(AgentReadyCloud).validate_python(cloud)
        access = TypeAdapter(list[Access]).validate_python(access or [])
        result = agent_ready(graph, cloud, access or [])
    except ValidationError:
        return _error(
            "Provide a valid graph, cloud set to aws, azure, or gcp, and access targets "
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
        f"Added {len(result.added)} controls; {len(result.assessment.present)} controls "
        f"are present for {cloud}.",
        data,
    )


@server.tool(
    name="test_failure",
    title="Test a failure",
    description=(
        "Use when calculating the impact of a node, zone, or region failure in a graph. "
        "Do not use for penetration testing or exploit attempts."
    ),
    annotations=READ_ONLY,
)
def test_failure_tool(graph: GraphInput, failure: FailureInput) -> CallToolResult:
    try:
        graph = Graph.model_validate(graph)
        failure = Failure.model_validate(failure)
        result = analyze_failure(graph, failure)
    except ValidationError:
        return _error(
            "Provide a valid graph and a failure with type node, zone, or region "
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
        f"location is unknown for {len(result.unknown)}.",
        data,
    )


@server.tool(
    name="compare_graphs",
    title="Compare graphs",
    description=(
        "Use when comparing two architecture graphs and reporting their differences. "
        "Do not use when the user asks to modify or deploy either graph."
    ),
    annotations=READ_ONLY,
)
def compare_graphs_tool(before: GraphInput, after: GraphInput) -> CallToolResult:
    try:
        before = Graph.model_validate(before)
        after = Graph.model_validate(after)
        result = compare_graphs(before, after)
    except ValidationError:
        return _error(
            "Provide valid before and after graphs with unique IDs and valid connections."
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
        "Do not use to validate, apply, or deploy Terraform."
    ),
    annotations=READ_ONLY,
)
def export_terraform_tool(graph: GraphInput) -> CallToolResult:
    try:
        graph = Graph.model_validate(graph)
        result = ship_graph(graph)
    except ValidationError:
        return _error("Provide a valid graph with unique IDs and valid connections.")
    except Exception:
        return _error("Terraform export failed. Check the graph and retry.")
    return _result(result.message, result.model_dump(mode="json"))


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
