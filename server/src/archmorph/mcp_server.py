import os
from typing import Any

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from starlette.applications import Starlette

from archmorph.agent_ready import Access, agent_ready
from archmorph.agent_ready import Cloud as AgentReadyCloud
from archmorph.capture import CaptureError, capture_terraform_with_warnings
from archmorph.catalog import Cloud
from archmorph.compare import compare_graphs
from archmorph.graph import Graph
from archmorph.morph import morph_cloud
from archmorph.stress import Failure, analyze_failure

server = MCPServer("Archmorph", version="0.1.0")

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
def capture_terraform_tool(files: dict[str, str]) -> CallToolResult:
    try:
        graph, warnings = capture_terraform_with_warnings(files)
    except CaptureError:
        return _error(
            "Terraform input is invalid. Use up to 50 plain relative .tf files, "
            "keep their total size at or below 1 MB, and fix Terraform syntax errors."
        )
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
def move_to_cloud_tool(graph: Graph, target_cloud: Cloud) -> CallToolResult:
    try:
        result = morph_cloud(graph, target_cloud)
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
    graph: Graph,
    cloud: AgentReadyCloud,
    access: list[Access] | None = None,
) -> CallToolResult:
    try:
        result = agent_ready(graph, cloud, access or [])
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
        "Use to calculate the impact of a node, zone, or region failure in a graph. "
        "Do not use for penetration testing or exploit attempts."
    ),
    annotations=READ_ONLY,
)
def test_failure_tool(graph: Graph, failure: Failure) -> CallToolResult:
    try:
        result = analyze_failure(graph, failure)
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
        "Use to compare two architecture graphs and report their differences. "
        "Do not use when the user asks to modify or deploy either graph."
    ),
    annotations=READ_ONLY,
)
def compare_graphs_tool(before: Graph, after: Graph) -> CallToolResult:
    try:
        result = compare_graphs(before, after)
    except Exception:
        return _error("Graph comparison failed. Check both graphs and retry.")
    data = result.model_dump(mode="json")
    return _result(
        f"Compared graphs: {len(result.nodes.added)} resources added, "
        f"{len(result.nodes.removed)} removed, and {len(result.nodes.changed)} changed.",
        data,
    )


def create_mcp_app() -> Starlette:
    return server.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        transport_security=TransportSecuritySettings(
            allowed_hosts=_allowed_hosts(),
            allowed_origins=[],
        ),
    )
