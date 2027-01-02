import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from threading import Barrier, Lock
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import anyio
import httpx
import openai
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.types import TextContent
from openai.types.responses import ResponseInputContentParam

from archmorph import model_usage, models
from archmorph.app import create_app
from archmorph.mcp_server import server
from archmorph.model_usage import DailyUsage, Usage

NOW = datetime(2026, 12, 31, 23, 59, 42, 500000, tzinfo=UTC)
LIMIT_MESSAGE = (
    "The AI limit for today is used up. It starts again at midnight UTC. "
    "Reading Terraform and all tests still work."
)
PROMPT = "private model input"
TEXT_BASE = 31 + 4096  # Serialized prompt and empty content/schema, plus framing.
RESERVED = TEXT_BASE + 16000


class Blobs:
    now = NOW
    advance_on_write: datetime | None = None
    denied_write = False
    denied_update = False
    race: Barrier | None = None

    def __init__(self) -> None:
        self.data: dict[date, tuple[str, bytes]] = {}
        self.lock = Lock()
        self.conflicts = 0
        self.version = 0

    def request(
        self, method: str, day: date, headers: dict[str, str], body: bytes | None = None
    ) -> tuple[int, str | None, str | None, bytes]:
        with self.lock:
            etag, current = self.data.get(day, (None, b""))
            if method == "PUT":
                if self.denied_write or (etag is not None and self.denied_update):
                    return 503, None, None, b""
                condition = {"If-Match": etag} if etag else {"If-None-Match": "*"}
                if not all(headers.get(key) == value for key, value in condition.items()):
                    self.conflicts += 1
                    return 412, None, None, b""
                assert headers["x-ms-blob-type"] == "BlockBlob"
                assert body is not None
                self.version += 1
                self.data[day] = (f'"v{self.version}"', body)
                if self.advance_on_write is not None:
                    self.now = self.advance_on_write
                    self.advance_on_write = None
                return 201, None, None, b""
            assert method == "GET"
        if etag is None:
            if self.race is not None:
                self.race.wait(timeout=5)
            return 404, None, "BlobNotFound", b""
        return 200, etag, None, current

    def usage(self, day: date | None = None) -> Usage:
        return Usage(**json.loads(self.data[day or NOW.date()][1]))


@pytest.fixture
def blobs(monkeypatch: pytest.MonkeyPatch) -> Blobs:
    blobs = Blobs()
    monkeypatch.setenv("ARCHMORPH_USAGE_BLOB", "https://example.blob.core.windows.net/usage/daily")
    monkeypatch.setenv("ARCHMORPH_DAILY_TOKENS", str(RESERVED))
    monkeypatch.setattr(
        model_usage, "datetime", SimpleNamespace(now=lambda _: blobs.now, combine=datetime.combine)
    )
    monkeypatch.setattr(DailyUsage, "_request", lambda _, *args: blobs.request(*args))
    return blobs


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    monkeypatch.setenv("ARCHMORPH_MODEL_ENDPOINT", "https://example.test")
    monkeypatch.setattr(models, "token_provider", lambda: lambda: "test")
    state = SimpleNamespace(calls=0, output_limits=[], retries=[], on_call=lambda: None, error=None)

    class Model:
        def __init__(self, **kwargs: Any) -> None:
            state.retries.append(kwargs["max_retries"])
            self.responses = self

        def __enter__(self) -> Model:
            return self

        def __exit__(self, *_: Any) -> None:
            pass

        def create(self, **kwargs: Any) -> SimpleNamespace:
            state.calls += 1
            state.output_limits.append(kwargs.get("max_output_tokens"))
            state.on_call()
            if state.error is not None:
                raise state.error
            return SimpleNamespace(
                usage=SimpleNamespace(input_tokens=42, output_tokens=7),
                status="completed",
                output=[],
                output_text="ok",
            )

    monkeypatch.setattr(models, "OpenAI", Model)
    return state


def read() -> str:
    return models.read("capture", PROMPT, [], {})


@pytest.mark.parametrize(("role", "output_limit"), [("capture", 16000), ("design", 32000)])
def test_exact_reservation_fits_and_actual_usage_is_saved(
    role: str,
    output_limit: int,
    monkeypatch: pytest.MonkeyPatch,
    blobs: Blobs,
    model: SimpleNamespace,
    caplog: pytest.LogCaptureFixture,
) -> None:
    reserved = TEXT_BASE + output_limit
    monkeypatch.setenv("ARCHMORPH_DAILY_TOKENS", str(reserved))

    def check_reservation() -> None:
        assert blobs.usage() == Usage(1, reserved)

    model.on_call = check_reservation
    with caplog.at_level(logging.INFO):
        assert models.read(role, PROMPT, [], {}) == "ok"
    assert blobs.usage() == Usage(1, 49)
    assert "calls=1 tokens=49" in caplog.text
    assert PROMPT not in caplog.text
    assert model.output_limits == [output_limit]
    assert model.retries == [0]
    with pytest.raises(models.ModelError, match=LIMIT_MESSAGE) as error:
        models.read(role, PROMPT, [], {})
    assert error.value.status == 429
    assert error.value.retry_after == 18
    assert model.calls == 1


@pytest.mark.parametrize(
    ("instructions", "content", "schema", "extra_tokens"),
    [
        pytest.param(PROMPT + " extra", [], {}, 6, id="instructions"),
        pytest.param(PROMPT, [{"type": "input_text", "text": "diagram"}], {}, 41, id="text"),
        pytest.param(PROMPT, [], {"type": "object"}, 16, id="schema"),
        pytest.param(
            PROMPT,
            [{"type": "input_image", "detail": "high", "image_url": "data:image/png;base64,AA=="}],
            {},
            64000,
            id="image",
        ),
        pytest.param(
            PROMPT + " extra",
            [
                {"type": "input_text", "text": "diagram"},
                {
                    "type": "input_image",
                    "detail": "high",
                    "image_url": "data:image/png;base64,AA==",
                },
            ],
            {"type": "object"},
            6 + 41 + 16 + 64000,
            id="combined",
        ),
    ],
)
def test_dispatch_requires_budget_for_each_input_cost(
    instructions: str,
    content: list[ResponseInputContentParam],
    schema: dict[str, Any],
    extra_tokens: int,
    monkeypatch: pytest.MonkeyPatch,
    blobs: Blobs,
    model: SimpleNamespace,
) -> None:
    required = RESERVED + extra_tokens
    monkeypatch.setenv("ARCHMORPH_DAILY_TOKENS", str(required - 1))
    with pytest.raises(models.ModelError, match=LIMIT_MESSAGE) as error:
        models.read("capture", instructions, content, schema)
    assert error.value.status == 429
    assert model.calls == 0
    assert not blobs.data

    def check_reservation() -> None:
        assert blobs.usage() == Usage(1, required)

    model.on_call = check_reservation
    monkeypatch.setenv("ARCHMORPH_DAILY_TOKENS", str(required))
    assert models.read("capture", instructions, content, schema) == "ok"
    assert blobs.usage() == Usage(1, 49)
    assert model.calls == 1


def test_under_limit_reuses_released_capacity(
    monkeypatch: pytest.MonkeyPatch, blobs: Blobs, model: SimpleNamespace
) -> None:
    monkeypatch.setenv("ARCHMORPH_DAILY_TOKENS", str(RESERVED + 50))
    assert read() == read() == "ok"
    assert blobs.usage() == Usage(2, 98)
    assert model.calls == 2


def test_in_flight_call_settles_against_its_original_day(
    blobs: Blobs, model: SimpleNamespace
) -> None:
    def cross_midnight() -> None:
        assert blobs.usage() == Usage(1, RESERVED)
        blobs.now = datetime(2027, 1, 1, tzinfo=UTC)

    model.on_call = cross_midnight
    assert read() == "ok"
    model.on_call = lambda: None
    assert read() == "ok"
    assert blobs.usage(NOW.date()) == blobs.usage(blobs.now.date()) == Usage(1, 49)
    assert model.calls == 2


def test_midnight_during_reservation_charges_the_new_day(
    blobs: Blobs, model: SimpleNamespace
) -> None:
    midnight = datetime(2027, 1, 1, tzinfo=UTC)
    blobs.advance_on_write = midnight

    def check_new_day() -> None:
        assert blobs.usage(NOW.date()) == Usage(0, 0)
        assert blobs.usage(midnight.date()) == Usage(1, RESERVED)

    model.on_call = check_new_day
    assert read() == "ok"
    assert blobs.usage(NOW.date()) == Usage(0, 0)
    assert blobs.usage(midnight.date()) == Usage(1, 49)
    assert model.calls == 1


def test_concurrent_calls_cannot_both_reserve(blobs: Blobs, model: SimpleNamespace) -> None:
    blobs.race = Barrier(2)

    def attempt() -> int:
        try:
            read()
        except models.ModelError as exc:
            return exc.status
        return 200

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: attempt(), range(2))) == [200, 429]
    assert model.calls == 1
    assert blobs.conflicts == 1
    assert blobs.usage() == Usage(1, 49)


def test_failed_call_keeps_reservation_when_usage_is_unknown(
    blobs: Blobs, model: SimpleNamespace
) -> None:
    model.error = TimeoutError()
    with pytest.raises(models.ModelError, match="reading service is unavailable"):
        read()
    assert blobs.usage() == Usage(1, RESERVED)
    with pytest.raises(models.ModelError, match=LIMIT_MESSAGE):
        read()
    assert model.calls == 1


def test_unavailable_storage_prevents_paid_call(blobs: Blobs, model: SimpleNamespace) -> None:
    blobs.denied_write = True
    with pytest.raises(models.ModelError, match="The AI limit could not be checked"):
        read()
    assert model.calls == 0
    assert not blobs.data


def test_an_answer_that_was_paid_for_is_kept_when_the_count_cannot_be_corrected(
    blobs: Blobs, model: SimpleNamespace
) -> None:
    blobs.denied_update = True
    assert read() == "ok"
    assert blobs.usage() == Usage(1, RESERVED)
    # The next call finds the full reservation, so the limit still holds.
    with pytest.raises(models.ModelError, match=LIMIT_MESSAGE):
        read()
    assert model.calls == 1


def test_a_call_that_azure_turned_away_costs_nothing(blobs: Blobs, model: SimpleNamespace) -> None:
    busy = httpx.Response(429, request=httpx.Request("POST", "https://example.test"))
    model.error = openai.RateLimitError("busy", response=busy, body=None)
    for _ in range(3):
        with pytest.raises(models.ModelError, match="throttled"):
            read()
    assert blobs.usage() == Usage(0, 0)
    model.error = None
    assert read() == "ok"
    assert blobs.usage() == Usage(1, 49)


def test_configured_address_requires_a_token_limit(
    monkeypatch: pytest.MonkeyPatch, blobs: Blobs, model: SimpleNamespace
) -> None:
    monkeypatch.delenv("ARCHMORPH_DAILY_TOKENS")
    with pytest.raises(models.ModelError, match="The AI limit could not be checked"):
        read()
    assert model.calls == 0
    assert not blobs.data


@pytest.mark.parametrize("token_limit", [None, "1"])
def test_no_usage_address_bypasses_budget(
    token_limit: str | None,
    monkeypatch: pytest.MonkeyPatch,
    blobs: Blobs,
    model: SimpleNamespace,
) -> None:
    monkeypatch.delenv("ARCHMORPH_USAGE_BLOB")
    if token_limit is None:
        monkeypatch.delenv("ARCHMORPH_DAILY_TOKENS")
    else:
        monkeypatch.setenv("ARCHMORPH_DAILY_TOKENS", token_limit)
    assert read() == "ok"
    assert model.retries == [1]
    assert not blobs.data


def test_storage_uses_managed_identity_and_fails_closed_on_network_error(
    monkeypatch: pytest.MonkeyPatch, model: SimpleNamespace
) -> None:
    monkeypatch.setenv("ARCHMORPH_USAGE_BLOB", "https://example.blob.core.windows.net/usage/daily")
    monkeypatch.setenv("ARCHMORPH_DAILY_TOKENS", str(RESERVED))
    monkeypatch.setattr(model_usage, "_credential", lambda: SimpleNamespace(get_token=get_token))
    calls: list[object] = []
    placeholder = "synthetic"

    def get_token(scope: str) -> SimpleNamespace:
        calls.append(scope)
        return SimpleNamespace(token=placeholder)

    class Offline:
        def __init__(self, host: str, *, timeout: int) -> None:
            calls.append((host, timeout))

        def request(self, method: str, path: str, *, body: bytes, headers: dict[str, str]) -> None:
            assert parsedate_to_datetime(headers["x-ms-date"]).tzinfo == UTC
            assert headers["x-ms-version"] == "2023-11-03"
            calls.append((method, path, headers["Authorization"]))
            raise OSError("the storage connection was lost")

        def close(self) -> None:
            pass

    monkeypatch.setattr(model_usage, "HTTPSConnection", Offline)
    with pytest.raises(models.ModelError, match="The AI limit could not be checked"):
        read()
    assert calls == [
        ("example.blob.core.windows.net", 5),
        "https://storage.azure.com/.default",
        ("GET", f"/usage/daily-{datetime.now(UTC).date()}.json", "Bearer " + placeholder),
    ]
    assert model.calls == 0


def test_limit_message_across_channels(
    monkeypatch: pytest.MonkeyPatch, blobs: Blobs, model: SimpleNamespace
) -> None:
    from a2a.client import A2ACardResolver, ClientConfig, create_client
    from a2a.types import Message, Part, Role, SendMessageRequest, TaskState
    from google.protobuf.json_format import MessageToDict, ParseDict  # type: ignore[import-untyped]
    from google.protobuf.struct_pb2 import Value  # type: ignore[import-untyped]

    monkeypatch.setenv("ARCHMORPH_DAILY_TOKENS", "1")
    app = create_app()
    data = {"text": "An application."}
    with TestClient(app) as rest:
        for path in ("/api/capture/description", "/api/design"):
            result = rest.post(path, json=data)
            assert result.status_code == 429
            assert result.json()["detail"] == LIMIT_MESSAGE
            assert result.headers["Retry-After"] == "18"
        terraform = rest.post(
            "/api/capture/terraform",
            json={"files": {"main.tf": 'resource "aws_instance" "vm" {}'}},
        )
        assert terraform.status_code == 200
        graph = terraform.json()
        graph.pop("warnings")
        node = graph["nodes"][0]["id"]
        failure = rest.post(
            "/api/stress/failure",
            json={"graph": graph, "failure": {"type": "node", "value": node}},
        )
        assert failure.status_code == 200
        assert failure.json()["affected"] == [{"node_id": node, "status": "failed", "path": [node]}]

    async def exercise() -> None:
        async with Client(server) as mcp:
            result = await mcp.call_tool("capture_description", data)
            assert result.is_error
            assert isinstance(result.content[0], TextContent)
            assert result.content[0].text == LIMIT_MESSAGE
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as transport:
            card = await A2ACardResolver(transport, "http://localhost:8000").get_agent_card()
            client = await create_client(
                card, ClientConfig(httpx_client=transport, streaming=False)
            )
            message = Message(
                role=Role.ROLE_USER,
                message_id=uuid4().hex,
                parts=[
                    Part(data=ParseDict({"skill": "capture_description", "input": data}, Value()))
                ],
            )
            async with client:
                responses = [
                    response
                    async for response in client.send_message(SendMessageRequest(message=message))
                ]
            task = responses[0].task
            assert task.status.state == TaskState.TASK_STATE_FAILED
            assert MessageToDict(task.artifacts[0].parts[0].data)["error"] == LIMIT_MESSAGE

    anyio.run(exercise)
    assert model.calls == 0
