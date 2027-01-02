import base64
import json
import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import anyio
import httpx
import pytest
from google.protobuf.json_format import MessageToDict, ParseDict  # type: ignore[import-untyped]
from google.protobuf.struct_pb2 import Value  # type: ignore[import-untyped]
from mcp import Client
from mcp.types import TextContent

from archmorph import models, repair
from archmorph.app import create_app
from archmorph.capture_model import MAX_IMAGE
from archmorph.compromise import analyze_compromise
from archmorph.graph import Graph
from archmorph.mcp_server import server
from archmorph.traffic import analyze_traffic

GRAPH = {
    "nodes": [
        {
            "id": "queue",
            "name": "Queue",
            "kind": "aws_sqs_queue",
            "provider": "aws",
            "evidence": {"source": "diagram", "status": "observed"},
        }
    ],
    "connections": [],
}
IMAGE = base64.b64encode(b"\x89PNG\r\n\x1a\nexample").decode()
ANSWER = json.dumps(
    {
        "nodes": [
            {
                "id": "app",
                "name": "application",
                "kind": "aws_instance",
                "quote": "application",
                "status": "observed",
            }
        ],
        "connections": [],
        "warnings": ["Check the connection."],
    }
)


@asynccontextmanager
async def agent_client(protocol: str) -> AsyncIterator[Any]:
    from a2a.client import A2ACardResolver, ClientConfig, create_client
    from a2a.types import Message, Part, Role, SendMessageRequest, TaskState

    if protocol == "mcp":
        async with Client(server) as client:

            async def call(name: str, data: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
                result = await client.call_tool(name, data)
                text = "\n".join(
                    part.text for part in result.content if isinstance(part, TextContent)
                )
                return bool(result.is_error), text, result.structured_content or {}

            yield call
    else:
        app = create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http_client:
            card = await A2ACardResolver(http_client, "http://localhost:8000").get_agent_card()
            a2a_client = await create_client(
                card, ClientConfig(httpx_client=http_client, streaming=False)
            )
            async with a2a_client:

                async def call(name: str, data: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
                    message = Message(
                        role=Role.ROLE_USER,
                        message_id=uuid4().hex,
                        parts=[Part(data=ParseDict({"skill": name, "input": data}, Value()))],
                    )
                    responses = [
                        response
                        async for response in a2a_client.send_message(
                            SendMessageRequest(message=message)
                        )
                    ]
                    task = responses[0].task
                    artifact = MessageToDict(task.artifacts[0].parts[0].data)
                    return (
                        task.status.state == TaskState.TASK_STATE_FAILED,
                        task.status.message.parts[0].text,
                        artifact.get("result", artifact),
                    )

                yield call


def test_agent_feature_parity_and_annotations() -> None:
    from a2a.client import A2ACardResolver

    async def exercise() -> None:
        async with Client(server) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app())
        ) as http_client:
            card = await A2ACardResolver(http_client, "http://localhost:8000").get_agent_card()
        assert set(tools) == {skill.id for skill in card.skills}
        for name in ("capture_diagram", "capture_description", "design_system"):
            tool = tools[name]
            assert tool.annotations is not None
            assert tool.description is not None
            assert tool.annotations.open_world_hint
            assert "AI model" in tool.description
            assert "check" in tool.description
            a2a_description = next(skill for skill in card.skills if skill.id == name).description
            assert tool.description.startswith(a2a_description)
            assert "structuredContent" not in a2a_description
        for name in ("test_compromise", "test_traffic"):
            tool = tools[name]
            assert tool.annotations is not None
            assert not tool.annotations.open_world_hint

    anyio.run(exercise)


@pytest.mark.parametrize("protocol", ["mcp", "a2a"])
def test_new_features_share_operations_and_summaries(
    protocol: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(models, "read", lambda *args: ANSWER)

    async def exercise() -> None:
        async with agent_client(protocol) as call:
            failed, summary, data = await call(
                "test_compromise", {"graph": GRAPH, "node_id": "queue"}
            )
            assert not failed
            assert data == analyze_compromise(Graph.model_validate(GRAPH), "queue").model_dump(
                mode="json"
            )
            assert all(limit in summary for limit in data["limits"])

            failed, summary, data = await call(
                "test_traffic", {"graph": GRAPH, "node_id": "queue", "multiplier": 2}
            )
            assert not failed
            assert data == analyze_traffic(Graph.model_validate(GRAPH), "queue", 2).model_dump(
                mode="json"
            )
            assert data["assumption"] in summary
            assert data["affected"][0]["buffer_warning"] in summary

            for name, input_data in (
                ("capture_diagram", {"name": "diagram.png", "data": IMAGE}),
                ("capture_description", {"text": "An application."}),
            ):
                failed, summary, data = await call(name, input_data)
                assert not failed
                if protocol == "mcp":
                    assert set(data) == {"graph", "warnings"}
                    graph = data["graph"]
                    moved, _, output = await call(
                        "move_to_cloud", {"graph": graph, "target_cloud": "gcp"}
                    )
                    assert not moved
                    assert output["graph"]["nodes"][0]["provider"] == "gcp"
                    assert "1 warning" in summary
                else:
                    assert set(data) == {"nodes", "connections", "warnings"}
                    graph = data
                assert graph["nodes"][0]["kind"] == "aws_instance"
                assert "check the result" in summary
                assert all(warning in summary for warning in data["warnings"])

    anyio.run(exercise)


@pytest.mark.parametrize("protocol", ["mcp", "a2a"])
@pytest.mark.parametrize("count", [0, 1, 10, 12])
def test_stress_summaries_include_bounded_priority_resources(protocol: str, count: int) -> None:
    evidence = {"source": "test", "status": "observed"}

    def graph(kinds: list[str]) -> dict[str, Any]:
        nodes = [
            {
                "id": "root",
                "name": "Root",
                "kind": "aws_lambda_function",
                "provider": "aws",
                "evidence": evidence,
            },
            *[
                {
                    "id": f"resource-{i:02}",
                    "name": f"Resource {i}",
                    "kind": kind,
                    "provider": "aws",
                    "evidence": evidence,
                }
                for i, kind in enumerate(kinds)
            ],
            {
                "id": "unreachable",
                "name": "Unreachable",
                "kind": "aws_db_instance",
                "provider": "aws",
                "evidence": evidence,
            },
        ]
        return {
            "nodes": nodes,
            "connections": [
                {
                    "id": f"edge-{i}",
                    "source": "root",
                    "target": f"resource-{i:02}",
                    "evidence": evidence,
                }
                for i in range(len(kinds))
            ],
        }

    async def exercise() -> None:
        async with agent_client(protocol) as call:
            kinds = ["aws_db_instance" if i % 2 == 0 else "aws_ecs_service" for i in range(count)]
            failed, summary, data = await call(
                "test_traffic", {"graph": graph(kinds), "node_id": "root", "multiplier": 2}
            )
            assert not failed
            priority = [
                item
                for item in data["affected"]
                if item["status"] in {"likely_bottleneck", "needs_configuration"}
            ]
            assert len(priority) == count
            for item in priority[:10]:
                assert (
                    f"{item['node_id']} ({item['status'].replace('_', ' ')}): {item['note']}"
                    in summary
                )
            for item in priority[10:]:
                assert item["node_id"] not in summary
            assert ("2 more priority resources." in summary) == (count == 12)
            assert ("No priority resources." in summary) == (count == 0)
            assert "unreachable" not in summary

            failed, summary, data = await call(
                "test_compromise", {"graph": graph(["aws_s3_bucket"] * count), "node_id": "root"}
            )
            assert not failed
            sensitive = [
                item["node_id"] for item in data["reachable"] if item["sensitivity"] == "sensitive"
            ]
            assert len(sensitive) == count
            for node_id in sensitive[:10]:
                assert node_id in summary
            for node_id in sensitive[10:]:
                assert node_id not in summary
            assert ("2 more sensitive resources." in summary) == (count == 12)
            assert ("Sensitive resources: none." in summary) == (count == 0)
            assert "unreachable" not in summary
            assert all(limit in summary for limit in data["limits"])

    anyio.run(exercise)


@pytest.mark.parametrize("protocol", ["mcp", "a2a"])
def test_new_features_errors_and_privacy(
    protocol: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("ARCHMORPH_MODEL_ENDPOINT", raising=False)
    caplog.set_level(logging.INFO)

    async def exercise() -> None:
        async with agent_client(protocol) as call:
            for name, input_data in (
                ("capture_diagram", {"name": "diagram.png", "data": IMAGE}),
                ("capture_description", {"text": "private description"}),
            ):
                failed, summary, _ = await call(name, input_data)
                assert failed and "not set up" in summary

            oversized = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * MAX_IMAGE).decode()
            failed, summary, _ = await call(
                "capture_diagram", {"name": "diagram.png", "data": oversized}
            )
            assert failed and ("5 MB" in summary or "too long" in summary)
            oversized_same_encoding_length = base64.b64encode(b"x" * (MAX_IMAGE + 1)).decode()
            failed, summary, _ = await call(
                "capture_diagram", {"name": "diagram.png", "data": oversized_same_encoding_length}
            )
            assert failed and "5 MB" in summary
            for image, expected in (("bad!", "base64"), (base64.b64encode(b"bad").decode(), "PNG")):
                failed, summary, _ = await call(
                    "capture_diagram", {"name": "diagram.png", "data": image}
                )
                assert failed and expected in summary
            for text in (" ", "x" * 20001):
                failed, _, _ = await call("capture_description", {"text": text})
                assert failed
            for name in ("test_compromise", "test_traffic"):
                data: dict[str, Any] = {"graph": GRAPH, "node_id": "missing"}
                if name == "test_traffic":
                    data["multiplier"] = 2
                failed, summary, _ = await call(name, data)
                assert failed and "does not match any node" in summary
            for multiplier in (1, 1001, "2", True):
                failed, _, _ = await call(
                    "test_traffic", {"graph": GRAPH, "node_id": "queue", "multiplier": multiplier}
                )
                assert failed
            failed, _, _ = await call("test_compromise", {"graph": GRAPH, "node_id": "queue"})
            assert not failed

            def unexpected(*args: Any) -> Any:
                raise ValueError("private description")

            monkeypatch.setattr("archmorph.agent_features.read_description", unexpected)
            failed, summary, _ = await call("capture_description", {"text": "private description"})
            assert failed and "private description" not in summary

    anyio.run(exercise)
    assert "private description" not in caplog.text


@pytest.mark.parametrize("protocol", ["mcp", "a2a"])
def test_model_calls_do_not_block_other_requests(
    protocol: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = threading.Event()
    release = threading.Event()

    def blocked(*args: Any) -> str:
        started.set()
        if not release.wait(10):
            raise RuntimeError("Timed out")
        return ANSWER

    monkeypatch.setattr(models, "read", blocked)

    async def exercise() -> None:
        async with agent_client(protocol) as call:

            async def read() -> None:
                failed, _, _ = await call("capture_description", {"text": "An application."})
                assert not failed

            try:
                async with anyio.create_task_group() as group:
                    group.start_soon(read)
                    with anyio.fail_after(3):
                        assert await anyio.to_thread.run_sync(started.wait, 2)
                        failed, _, _ = await call(
                            "test_compromise", {"graph": GRAPH, "node_id": "queue"}
                        )
                        assert not failed
                    release.set()
            finally:
                release.set()

    anyio.run(exercise)


@pytest.mark.parametrize("protocol", ["mcp", "a2a"])
def test_an_agent_finds_a_repair_and_checks_it_again(
    monkeypatch: pytest.MonkeyPatch, protocol: str
) -> None:
    evidence = {"source": "test", "status": "stated"}
    graph = {
        "nodes": [
            {"id": name, "name": name, "kind": "aws_instance", "provider": "aws"}
            | {"region": None, "evidence": evidence}
            for name in ("agent", "data")
        ],
        "connections": [
            {"id": "way", "source": "agent", "target": "data", "kind": "needs"}
            | {"kind_status": "stated", "evidence": evidence}
        ],
    }
    ends = {"sources": ["agent"], "targets": ["data"]}
    promises = [{"id": "ask", "kind": "only_with_approval", **ends}]
    asked = {"graph": graph, "promises": promises, "promise_id": "ask"}

    async def scenario() -> None:
        async with agent_client(protocol) as call:
            failed, summary, data = await call("repair_promise", asked)
            assert not failed
            best = data["repairs"][0]
            assert best["changes"] == [{"type": "approval", "link_id": "way"}]
            assert f"Repair 1: {best['action']} {best['cost']}" in summary
            assert data["note"] in summary
            # The repaired design goes back as it came, and the promise holds.
            failed, _, checked = await call(
                "check_promises", {"graph": best["graph"], "promises": promises}
            )
            assert not failed
            assert checked["answers"] == best["answers"]
            assert checked["answers"][0]["answer"] == "holds"

            failed, summary, _ = await call("repair_promise", asked | {"promise_id": "other"})
            assert failed and "No promise has the ID other" in summary

            monkeypatch.setattr(repair, "MAX_SECONDS", -1)
            failed, summary, data = await call("repair_promise", asked)
            assert not failed and data["complete"] is False
            assert "Not everything was tried" in summary

    anyio.run(scenario)
