from typing import Any, cast
from uuid import uuid4

import anyio
import httpx
import pytest

from archmorph.app import create_app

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

SKILLS = {
    "capture_terraform",
    "move_to_cloud",
    "make_agent_ready",
    "test_failure",
    "compare_graphs",
    "export_terraform",
}


def test_agent_card_and_all_skills_use_the_official_client_in_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("A2A_PUBLIC_URL", "https://archmorph.example")
    app = create_app()

    async def exercise() -> None:
        from a2a.client import A2ACardResolver, ClientConfig, create_client
        from a2a.types import Message, Part, Role, SendMessageRequest, TaskState
        from google.protobuf.json_format import MessageToDict, ParseDict  # type: ignore[import-untyped]
        from google.protobuf.struct_pb2 import Value  # type: ignore[import-untyped]

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http_client:
            card = await A2ACardResolver(http_client, "https://archmorph.example").get_agent_card()
            assert card.name == "Archmorph"
            assert card.supported_interfaces[0].url == "https://archmorph.example/a2a"
            assert card.supported_interfaces[0].protocol_version == "1.0"
            assert {skill.id for skill in card.skills} == SKILLS
            assert all(skill.examples for skill in card.skills)
            assert not card.signatures

            client = await create_client(
                card,
                ClientConfig(httpx_client=http_client, streaming=False),
            )

            async def send(data: dict[str, object]) -> tuple[Any, dict[str, Any]]:
                message = Message(
                    role=Role.ROLE_USER,
                    message_id=uuid4().hex,
                    parts=[Part(data=ParseDict(data, Value()))],
                )
                responses = [
                    response
                    async for response in client.send_message(SendMessageRequest(message=message))
                ]
                assert len(responses) == 1
                assert responses[0].HasField("task")
                task = cast(Any, responses[0].task)
                assert task.status.state == TaskState.TASK_STATE_COMPLETED
                assert len(task.artifacts) == 1
                artifact = cast(dict[str, Any], MessageToDict(task.artifacts[0].parts[0].data))
                return task, artifact

            async with client:
                task, artifact = await send(
                    {
                        "skill": "capture_terraform",
                        "input": {"files": {"main.tf": 'resource "aws_instance" "vm" {}'}},
                    }
                )
                assert artifact["skill"] == "capture_terraform"
                assert artifact["result"]["nodes"][0]["kind"] == "aws_instance"
                assert task.status.state == TaskState.TASK_STATE_COMPLETED

                _, artifact = await send(
                    {"skill": "move_to_cloud", "input": {"graph": GRAPH, "target_cloud": "gcp"}}
                )
                assert artifact["result"]["graph"]["nodes"][0]["provider"] == "gcp"

                _, artifact = await send(
                    {
                        "skill": "make_agent_ready",
                        "input": {"graph": GRAPH, "cloud": "aws", "access": []},
                    }
                )
                assert len(artifact["result"]["added"]) == 8

                _, artifact = await send(
                    {
                        "skill": "test_failure",
                        "input": {
                            "graph": GRAPH,
                            "failure": {"type": "node", "value": "vm"},
                        },
                    }
                )
                assert artifact["result"]["affected_count"] == 1

                _, artifact = await send(
                    {
                        "skill": "compare_graphs",
                        "input": {
                            "before": {"nodes": [], "connections": []},
                            "after": GRAPH,
                        },
                    }
                )
                assert len(artifact["result"]["nodes"]["added"]) == 1

                _, artifact = await send({"skill": "export_terraform", "input": {"graph": GRAPH}})
                assert artifact["result"]["validated"] is False
                assert "main.tf" in artifact["result"]["files"]

    anyio.run(exercise)


def test_unknown_invalid_and_free_text_are_completed_with_guidance() -> None:
    app = create_app()

    async def exercise() -> None:
        from a2a.client import A2ACardResolver, ClientConfig, create_client
        from a2a.types import Message, Part, Role, SendMessageRequest, TaskState
        from google.protobuf.json_format import MessageToDict, ParseDict
        from google.protobuf.struct_pb2 import Value

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http_client:
            card = await A2ACardResolver(http_client, "http://localhost:8000").get_agent_card()
            client = await create_client(
                card,
                ClientConfig(httpx_client=http_client, streaming=False),
            )

            async def send(part: Any) -> dict[str, Any]:
                message = Message(
                    role=Role.ROLE_USER,
                    message_id=uuid4().hex,
                    parts=[part],
                )
                responses = [
                    response
                    async for response in client.send_message(SendMessageRequest(message=message))
                ]
                assert len(responses) == 1
                task = cast(Any, responses[0].task)
                assert task.status.state == TaskState.TASK_STATE_COMPLETED
                return cast(dict[str, Any], MessageToDict(task.artifacts[0].parts[0].data))

            async with client:
                unknown = await send(
                    Part(data=ParseDict({"skill": "unknown", "input": {}}, Value()))
                )
                assert "Unknown skill" in unknown["error"]
                assert {item["skill"] for item in unknown["skills"]} == SKILLS

                invalid = await send(
                    Part(
                        data=ParseDict(
                            {"skill": "move_to_cloud", "input": {"graph": GRAPH}},
                            Value(),
                        )
                    )
                )
                assert invalid["error"] == "Invalid input for move_to_cloud."
                assert "expected_input" in invalid

                too_large = await send(
                    Part(
                        data=ParseDict(
                            {
                                "skill": "capture_terraform",
                                "input": {"files": {"main.tf": " " * 1_000_001}},
                            },
                            Value(),
                        )
                    )
                )
                assert "Terraform files must total at most 1 MB" in too_large["error"]

                free_text = await send(Part(text="Please design an architecture"))
                assert "structured data part" in free_text["error"]
                assert {item["skill"] for item in free_text["skills"]} == SKILLS

    anyio.run(exercise)
