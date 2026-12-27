from copy import deepcopy

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.types import CallToolResult, TextContent

from archmorph.app import create_app
from archmorph.mcp_server import server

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

            captured = await client.call_tool(
                "capture_terraform",
                {"files": {"main.tf": 'resource "aws_instance" "vm" {}'}},
            )
            assert not captured.is_error
            assert captured.structured_content["nodes"][0]["kind"] == "aws_instance"
            assert "Captured 1 resources" in tool_text(captured)

            moved = await client.call_tool("move_to_cloud", {"graph": GRAPH, "target_cloud": "gcp"})
            assert not moved.is_error
            assert moved.structured_content["graph"]["nodes"][0]["provider"] == "gcp"

            agent_ready = await client.call_tool(
                "make_agent_ready",
                {
                    "graph": GRAPH,
                    "cloud": "aws",
                    "access": [{"node_id": "vm", "access": "read"}],
                },
            )
            assert not agent_ready.is_error
            assert len(agent_ready.structured_content["added"]) == 8
            assert len(agent_ready.structured_content["graph"]["nodes"]) == 9

            failed = await client.call_tool(
                "test_failure",
                {"graph": GRAPH, "failure": {"type": "node", "value": "vm"}},
            )
            assert not failed.is_error
            assert failed.structured_content["affected_count"] == 1

            after = deepcopy(GRAPH)
            after["nodes"][0]["name"] = "Updated VM"
            compared = await client.call_tool("compare_graphs", {"before": GRAPH, "after": after})
            assert not compared.is_error
            assert len(compared.structured_content["nodes"]["changed"]) == 1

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
            assert "at or below 1 MB" in tool_text(oversized)

    anyio.run(exercise)


def test_streamable_http_rejects_foreign_origins_and_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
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
            "/mcp",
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
                "/mcp",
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


def test_streamable_http_serves_mcp_at_configured_mount(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "testserver")
    app = create_app()

    with TestClient(app) as client:
        response = client.post(
            "/mcp",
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
        )

    assert response.status_code == 200
    assert "capture_terraform" in response.text
    assert "mcp-session-id" not in response.headers
