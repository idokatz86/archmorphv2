from pathlib import Path

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.types import CallToolResult, TextContent

from archmorph.app import create_app
from archmorph.graph import Graph
from archmorph.mcp_server import server
from archmorph.ship import ship_graph

GRAPH = {
    "nodes": [
        {
            "id": "vm",
            "name": "VM",
            "kind": "aws_instance",
            "provider": "aws",
            "region": "us-east-1",
            "zones": ["us-east-1a"],
            "evidence": {"source": "diagram", "status": "observed"},
        }
    ],
    "connections": [],
}


def tool_text(result: CallToolResult) -> str:
    return "\n".join(item.text for item in result.content if isinstance(item, TextContent))


def test_tools_share_operations_and_return_structured_results() -> None:
    async def exercise() -> None:
        async with Client(server) as client:
            response = await client.list_tools()
            tools = {tool.name: tool for tool in response.tools}
            assert set(tools) == {
                "capture_terraform",
                "move_to_cloud",
                "make_agent_ready",
                "test_failure",
                "compare_graphs",
                "export_terraform",
                "test_compromise",
                "test_traffic",
                "check_promises",
                "repair_promise",
                "capture_diagram",
                "capture_description",
                "design_system",
            }
            assert all(
                tool.annotations is not None and tool.annotations.read_only_hint
                for tool in tools.values()
            )
            assert all(
                tool.description is not None
                and "Use when" in tool.description
                and "Do not use" in tool.description
                for tool in tools.values()
            )
            terraform = 'resource "aws_instance" "vm" {}\n' + "".join(
                f'module "part{i}" {{ source = "./part{i}" }}\n' for i in range(4)
            )
            captured = await client.call_tool(
                "capture_terraform", {"files": {"main.tf": terraform}}
            )
            assert not captured.is_error
            assert captured.structured_content is not None
            before = captured.structured_content["graph"]
            assert before["nodes"][0]["kind"] == "aws_instance"
            assert "Captured 1 resources" in tool_text(captured)
            warnings = [f"main.tf:{line}: module block was not expanded" for line in range(2, 6)]
            assert captured.structured_content["warnings"] == warnings
            assert "4 warnings" in tool_text(captured)
            assert all(warning in tool_text(captured) for warning in warnings[:3])
            assert warnings[3] not in tool_text(captured)

            moved = await client.call_tool(
                "move_to_cloud", {"graph": before, "target_cloud": "gcp"}
            )
            assert not moved.is_error
            assert moved.structured_content is not None
            after = moved.structured_content["graph"]
            assert after["nodes"][0]["provider"] == "gcp"

            agent_ready = await client.call_tool(
                "make_agent_ready",
                {
                    "graph": GRAPH,
                    "cloud": "aws",
                    "access": [{"node_id": "vm", "access": "read"}],
                },
            )
            assert not agent_ready.is_error
            assert len(agent_ready.structured_content["added"]) == 6
            assert len(agent_ready.structured_content["graph"]["nodes"]) == 7
            assert "Added 6 parts: Agent workspace, " in tool_text(agent_ready)
            assert "Isolated code execution: Agent workspace." in tool_text(agent_ready)

            failed = await client.call_tool(
                "test_failure",
                {"graph": after, "failure": {"type": "node", "value": after["nodes"][0]["id"]}},
            )
            assert not failed.is_error
            assert failed.structured_content["affected_count"] == 1

            compared = await client.call_tool("compare_graphs", {"before": before, "after": after})
            assert not compared.is_error
            assert len(compared.structured_content["nodes"]["changed"]) == 1

            exported = await client.call_tool("export_terraform", {"graph": after})
            assert not exported.is_error
            expected = ship_graph(Graph.model_validate(after)).model_dump(mode="json")
            assert exported.structured_content == expected
            assert exported.structured_content["validated"] is False
            assert "not been checked by Terraform" in tool_text(exported)

            for name in ("capture_terraform", "capture_diagram", "capture_description"):
                tool = tools[name]
                assert tool.output_schema is not None
                assert set(tool.output_schema["required"]) == {"graph", "warnings"}
                assert tool.description is not None
                assert "structuredContent.graph" in tool.description
                assert "warnings" in tool.description
            for name in ("move_to_cloud", "make_agent_ready"):
                schema = tools[name].output_schema
                assert schema is not None and "graph" in schema["required"]

    anyio.run(exercise)


def test_tool_errors_explain_invalid_and_oversized_input() -> None:
    async def exercise() -> None:
        async with Client(server) as client:
            invalid = await client.call_tool(
                "test_failure",
                {
                    "graph": GRAPH,
                    "failure": {"type": "region", "value": "not-a-region"},
                },
            )
            assert invalid.is_error
            assert "does not match any node" in tool_text(invalid)
            assert "Check the failure value" in tool_text(invalid)

            malformed = await client.call_tool(
                "test_failure",
                {"graph": GRAPH, "failure": {"type": "region", "value": " "}},
            )
            assert malformed.is_error
            assert "non-blank value" in tool_text(malformed)
            assert "ValidationError" not in tool_text(malformed)

            oversized = await client.call_tool(
                "capture_terraform",
                {"files": {"main.tf": " " * 1_000_001}},
            )
            assert oversized.is_error
            assert "Terraform files must total at most 1 MB" in tool_text(oversized)
            assert "Correct the Terraform files" in tool_text(oversized)

            duplicate = await client.call_tool(
                "capture_terraform",
                {"files": {"main.tf": 'resource "aws_instance" "vm" {}\n' * 2}},
            )
            assert duplicate.is_error
            assert "main.tf:2: Duplicate resource aws_instance.vm" in tool_text(duplicate)
            assert "Correct the Terraform files" in tool_text(duplicate)

            invalid_graph = await client.call_tool(
                "export_terraform", {"graph": {"nodes": [GRAPH["nodes"][0]] * 2}}
            )
            assert invalid_graph.is_error
            assert "unique IDs" in tool_text(invalid_graph)

            unknown_graph_field = await client.call_tool(
                "move_to_cloud", {"graph": {**GRAPH, "warnings": []}, "target_cloud": "gcp"}
            )
            assert unknown_graph_field.is_error
            assert "Provide a valid graph" in tool_text(unknown_graph_field)

    anyio.run(exercise)


def test_all_tools_reject_unknown_arguments() -> None:
    arguments: dict[str, dict[str, object]] = {
        "capture_terraform": {"files": {"main.tf": ""}},
        "move_to_cloud": {"graph": GRAPH, "target_cloud": "aws"},
        "make_agent_ready": {"graph": GRAPH, "cloud": "aws"},
        "test_failure": {"graph": GRAPH, "failure": {"type": "node", "value": "vm"}},
        "compare_graphs": {"before": GRAPH, "after": GRAPH},
        "export_terraform": {"graph": GRAPH},
        "test_compromise": {"graph": GRAPH, "node_id": "vm"},
        "test_traffic": {"graph": GRAPH, "node_id": "vm", "multiplier": 2},
        "check_promises": {
            "graph": GRAPH,
            "promises": [
                {
                    "id": "up",
                    "kind": "keeps_working",
                    "parts": ["vm"],
                    "loss": {"type": "node", "value": "vm"},
                }
            ],
        },
        "repair_promise": {
            "graph": GRAPH,
            "promises": [
                {"id": "up", "kind": "never_reaches", "sources": ["vm"], "targets": ["vm"]}
            ],
            "promise_id": "up",
        },
        "capture_diagram": {"name": "diagram.png", "data": "iVBORw0KGgo="},
        "capture_description": {"text": "An application."},
        "design_system": {"text": "An application."},
    }

    async def exercise() -> None:
        async with Client(server) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert set(tools) == set(arguments)
            for name, valid in arguments.items():
                schema = tools[name].input_schema
                assert schema["additionalProperties"] is False
                allowed = set(schema["properties"])
                unknown = {"acess": "read", "unexpected": True}
                result = await client.call_tool(name, {**valid, **unknown})
                assert result.is_error
                message = tool_text(result)
                assert all(argument in message for argument in unknown)
                assert all(argument in message for argument in allowed)
                assert "Allowed" in message

    anyio.run(exercise)


def test_unexpected_tool_errors_remain_generic(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("internal detail")

    monkeypatch.setattr("archmorph.mcp_server.capture_terraform_with_warnings", fail)
    monkeypatch.setattr("archmorph.mcp_server.ship_graph", fail)

    async def exercise() -> None:
        async with Client(server) as client:
            for name, arguments in (
                ("capture_terraform", {"files": {"main.tf": ""}}),
                ("export_terraform", {"graph": GRAPH}),
            ):
                result = await client.call_tool(name, arguments)
                assert result.is_error
                assert "failed" in tool_text(result)
                assert "internal detail" not in tool_text(result)

    anyio.run(exercise)


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_streamable_http_rejects_foreign_origins_and_hosts(
    monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "archmorph.example:8443")
    app = create_app()
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/list",
        "params": {
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": {},
            }
        },
    }

    with TestClient(app, base_url="http://archmorph.example:8443") as client:
        response = client.post(
            path,
            json=request,
            headers={
                "Origin": "https://untrusted.example",
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2026-07-28",
                "MCP-Method": "tools/list",
            },
        )
        assert response.status_code == 403
        assert (
            client.post(
                path,
                json=request,
                headers={
                    "Host": "untrusted.example",
                    "Accept": "application/json, text/event-stream",
                    "MCP-Protocol-Version": "2026-07-28",
                    "MCP-Method": "tools/list",
                },
            ).status_code
            == 421
        )


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_streamable_http_serves_mcp_at_configured_mount(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, path: str
) -> None:
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "testserver")
    (tmp_path / "index.html").write_text("web build")
    app = create_app(web_dist=tmp_path)

    with TestClient(app) as client:
        response = client.post(
            path,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/list",
                "params": {
                    "_meta": {
                        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                        "io.modelcontextprotocol/clientCapabilities": {},
                    }
                },
            },
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2026-07-28",
                "MCP-Method": "tools/list",
            },
            follow_redirects=False,
        )

    assert response.status_code == 200
    assert "capture_terraform" in response.text
    assert "mcp-session-id" not in response.headers


def test_failure_summary_does_not_blame_a_location_for_a_link() -> None:
    evidence = {"source": "diagram", "status": "observed"}
    graph = {
        "nodes": [
            {**GRAPH["nodes"][0], "id": node_id, "name": node_id}
            for node_id in ("suffix", "archive")
        ],
        "connections": [
            {
                "id": "link",
                "source": "archive",
                "target": "suffix",
                "evidence": evidence,
                "kind": "unknown",
            }
        ],
    }

    async def exercise() -> None:
        async with Client(server) as client:
            result = await client.call_tool(
                "test_failure", {"graph": graph, "failure": {"type": "node", "value": "suffix"}}
            )
            assert not result.is_error
            assert result.structured_content is not None
            assert result.structured_content["unknown"] == ["archive"]
            assert tool_text(result) == (
                "Failure affects 1 of 2 resources; "
                "cannot tell for 1, because of an unknown location or link."
            )

    anyio.run(exercise)
