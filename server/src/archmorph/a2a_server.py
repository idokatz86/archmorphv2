import json
import os
from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import urlsplit

# The SDK warns when its optional legacy tracing implementation is active.
os.environ.setdefault("OTEL_INSTRUMENTATION_A2A_SDK_ENABLED", "false")

from a2a.helpers import (
    new_artifact,
    new_task_from_user_message,
    new_text_status_update_event,
)
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.context import ServerCallContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes
from a2a.server.routes.jsonrpc_dispatcher import JsonRpcDispatcher
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    GetTaskRequest,
    ListTasksRequest,
    ListTasksResponse,
    Message,
    Part,
    SendMessageRequest,
    Task,
    TaskArtifactUpdateEvent,
    TaskState,
)
from a2a.utils.errors import TaskNotFoundError, UnsupportedOperationError
from google.protobuf.json_format import MessageToDict, ParseDict  # type: ignore[import-untyped]
from google.protobuf.struct_pb2 import Value  # type: ignore[import-untyped]
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from archmorph.agent_features import FEATURES, run_feature, summarize_feature
from archmorph.agent_ready import MorphRequest as AgentReadyRequest
from archmorph.agent_ready import MorphResult, agent_ready, summarize
from archmorph.capture import CaptureRequest, capture_terraform_with_warnings
from archmorph.compare import CompareRequest, compare_graphs
from archmorph.errors import VALIDATION_MESSAGES
from archmorph.graph import limit_message
from archmorph.models import ModelError
from archmorph.morph import MorphRequest as CloudMorphRequest
from archmorph.morph import morph_cloud
from archmorph.ship import ShipRequest, ship_graph
from archmorph.stress import FailureRequest, analyze_failure

_SKILL_DETAILS = {
    "capture_terraform": (
        "Capture Terraform files as a graph.",
        '{"files":{"main.tf":"resource \\"aws_instance\\" \\"vm\\" {}"}}',
        {"files": {"main.tf": 'resource "aws_instance" "vm" {}'}},
    ),
    "move_to_cloud": (
        "Map a graph to AWS, Azure, or GCP.",
        '{"graph":{"nodes":[],"connections":[]},"target_cloud":"aws"}',
        {"graph": {"nodes": [], "connections": []}, "target_cloud": "aws"},
    ),
    "make_agent_ready": (
        "Add agent identity, tool routing, approvals, and runtime controls to a graph.",
        '{"graph":{"nodes":[],"connections":[]},"cloud":"aws","access":[]}',
        {"graph": {"nodes": [], "connections": []}, "cloud": "aws", "access": []},
    ),
    "test_failure": (
        "Calculate the impact of a node, zone, or region failure.",
        '{"graph":{"nodes":[{"id":"vm","name":"VM","kind":"aws_instance","provider":"aws","evidence":{"source":"diagram","status":"observed"}}],"connections":[]},"failure":{"type":"node","value":"vm"}}',
        {
            "graph": {
                "nodes": [
                    {
                        "id": "vm",
                        "name": "VM",
                        "kind": "aws_instance",
                        "provider": "aws",
                        "evidence": {"source": "diagram", "status": "observed"},
                    }
                ],
                "connections": [],
            },
            "failure": {"type": "node", "value": "vm"},
        },
    ),
    "compare_graphs": (
        "Compare two architecture graphs.",
        '{"before":{"nodes":[],"connections":[]},"after":{"nodes":[],"connections":[]}}',
        {"before": {"nodes": [], "connections": []}, "after": {"nodes": [], "connections": []}},
    ),
    "export_terraform": (
        "Export a graph as Terraform starting-point files and a decision record.",
        '{"graph":{"nodes":[],"connections":[]}}',
        {"graph": {"nodes": [], "connections": []}},
    ),
}
_SKILL_DETAILS.update(
    {
        name: (description, json.dumps(example, separators=(",", ":")), example)
        for name, (description, example) in FEATURES.items()
    }
)


def _public_url() -> str:
    value = os.environ.get("A2A_PUBLIC_URL", "http://localhost:8000").rstrip("/")
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        raise ValueError("A2A_PUBLIC_URL must be an HTTP(S) origin without a path.")
    return value


def agent_card() -> AgentCard:
    public_url = _public_url()
    return AgentCard(
        name="Archmorph",
        description=(
            "Deterministic architecture capture, morphing, stress analysis, comparison, and export."
        ),
        supported_interfaces=[
            AgentInterface(
                protocol_binding="JSONRPC",
                protocol_version="1.0",
                url=f"{public_url}/a2a",
            )
        ],
        version="0.1.0",
        capabilities=AgentCapabilities(streaming=False, push_notifications=False),
        default_input_modes=["application/json"],
        default_output_modes=["application/json"],
        skills=[
            AgentSkill(
                id=name,
                name=name.replace("_", " ").title(),
                description=description,
                tags=[name.split("_", maxsplit=1)[0], "architecture"],
                examples=[f'{{"skill":"{name}","input":{example}}}'],
                input_modes=["application/json"],
                output_modes=["application/json"],
            )
            for name, (description, example, _) in _SKILL_DETAILS.items()
        ],
    )


def _guidance(error: str) -> dict[str, Any]:
    skills = [
        {
            "skill": name,
            "description": description,
            "expected_input": example,
        }
        for name, (description, _, example) in _SKILL_DETAILS.items()
    ]
    return {
        "error": error,
        "expected_input": {"skill": "one listed skill", "input": "that skill's expected input"},
        "skills": skills,
    }


def _run_skill(skill: str, data: object) -> dict[str, Any]:
    if not isinstance(data, Mapping):
        raise ValueError("Input must be an object.")
    if skill in FEATURES:
        return run_feature(skill, data)
    if skill == "capture_terraform":
        capture_request = CaptureRequest.model_validate(data)
        graph, warnings = capture_terraform_with_warnings(capture_request.files)
        return {**graph.model_dump(mode="json"), "warnings": warnings}
    if skill == "move_to_cloud":
        morph_request = CloudMorphRequest.model_validate(data)
        return morph_cloud(morph_request.graph, morph_request.target_cloud).model_dump(mode="json")
    if skill == "make_agent_ready":
        agent_ready_request = AgentReadyRequest.model_validate(data)
        return agent_ready(
            agent_ready_request.graph, agent_ready_request.cloud, agent_ready_request.access
        ).model_dump(mode="json")
    if skill == "test_failure":
        failure_request = FailureRequest.model_validate(data)
        return analyze_failure(failure_request.graph, failure_request.failure).model_dump(
            mode="json"
        )
    if skill == "compare_graphs":
        compare_request = CompareRequest.model_validate(data)
        return compare_graphs(compare_request.before, compare_request.after).model_dump(mode="json")
    if skill == "export_terraform":
        ship_request = ShipRequest.model_validate(data)
        return ship_graph(ship_request.graph).model_dump(mode="json")
    raise KeyError(skill)


class ArchmorphExecutor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        message = context.message
        if message is None:
            return
        task = context.current_task or new_task_from_user_message(message)
        await event_queue.enqueue_event(task)

        state = TaskState.TASK_STATE_FAILED
        data_parts = [part for part in message.parts if part.HasField("data")]
        if len(data_parts) != 1 or len(message.parts) != 1:
            result = _guidance(
                "Send one structured data part with a skill name and that skill's input."
            )
            status_text = result["error"]
        else:
            request = MessageToDict(data_parts[0].data)
            if (
                not isinstance(request, dict)
                or set(request) != {"skill", "input"}
                or not isinstance(request["skill"], str)
            ):
                result = _guidance(
                    "Structured input must contain exactly a skill name and its input."
                )
                status_text = result["error"]
            else:
                skill = request["skill"]
                if skill not in _SKILL_DETAILS:
                    result = _guidance("Unknown skill.")
                    status_text = result["error"]
                else:
                    try:
                        output = await run_in_threadpool(_run_skill, skill, request["input"])
                        if skill in FEATURES:
                            status_text = summarize_feature(skill, output)
                        elif skill == "make_agent_ready":
                            status_text = summarize(MorphResult.model_validate(output))
                        else:
                            status_text = f"{skill} completed."
                        result = {"skill": skill, "result": output}
                        state = TaskState.TASK_STATE_COMPLETED
                    except ValidationError as exc:
                        error = exc.errors(include_url=False)[0]
                        field = ".".join(str(part) for part in error["loc"])[:200] or "input"
                        reason = VALIDATION_MESSAGES.get(error["type"], "Invalid value.")
                        result = _guidance(limit_message(exc) or f"{field}: {reason}")
                        status_text = result["error"]
                    except ValueError as exc:
                        result = _guidance(str(exc))
                        status_text = result["error"]
                    except ModelError as exc:
                        result = _guidance(exc.detail)
                        status_text = result["error"]
                    except Exception:
                        result = _guidance(
                            f"{skill} could not complete. Check the input and retry."
                        )
                        status_text = result["error"]

        artifact = new_artifact(
            [Part(data=ParseDict(result, Value()))],
            name="result",
        )
        await event_queue.enqueue_event(
            TaskArtifactUpdateEvent(
                task_id=task.id,
                context_id=task.context_id,
                artifact=artifact,
            )
        )
        await event_queue.enqueue_event(
            new_text_status_update_event(
                task_id=task.id,
                context_id=task.context_id,
                state=state,
                text=status_text,
            )
        )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        return None


class RequestScopedHandler(DefaultRequestHandler):
    async def on_get_task(self, params: GetTaskRequest, context: ServerCallContext) -> Task | None:
        raise TaskNotFoundError("Tasks are not kept after the request.")

    async def on_list_tasks(
        self, params: ListTasksRequest, context: ServerCallContext
    ) -> ListTasksResponse:
        raise UnsupportedOperationError("Tasks are not kept after the request.")

    async def on_message_send(
        self, params: SendMessageRequest, context: ServerCallContext
    ) -> Message | Task:
        if params.configuration.return_immediately:
            raise UnsupportedOperationError(
                "Only blocking requests are supported; tasks are not kept."
            )
        return cast(Message | Task, await super().on_message_send(params, context))


def create_a2a_routes() -> list[Route]:
    card = agent_card()

    async def handle_request(request: Request) -> Response:
        handler = RequestScopedHandler(
            agent_executor=ArchmorphExecutor(),
            task_store=InMemoryTaskStore(),
            agent_card=card,
        )
        try:
            return await JsonRpcDispatcher(request_handler=handler).handle_requests(request)
        finally:
            await handler.aclose()

    return [
        *create_agent_card_routes(card),
        Route("/a2a", endpoint=handle_request, methods=["POST"]),
    ]
