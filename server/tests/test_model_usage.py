import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from threading import Barrier, Lock
from types import SimpleNamespace
from uuid import uuid4

import anyio
import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.types import TextContent

from archmorph import model_usage, models
from archmorph.app import create_app
from archmorph.mcp_server import server
from archmorph.model_usage import DailyUsage, LimitReached, Usage, UsageUnavailable

NOW = datetime(2026, 12, 31, 23, 59, 42, 500000, tzinfo=UTC)
LIMIT_MESSAGE = (
    "The AI limit for today is used up. It starts again at midnight UTC. "
    "Reading Terraform and all tests still work."
)
RESERVED = 100


class Blobs:
    now = NOW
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
    monkeypatch.setattr(
        model_usage, "datetime", SimpleNamespace(now=lambda _: blobs.now, combine=datetime.combine)
    )
    monkeypatch.setattr(DailyUsage, "_request", lambda _, *args: blobs.request(*args))
    return blobs


@pytest.fixture
def budget(blobs: Blobs, monkeypatch: pytest.MonkeyPatch) -> DailyUsage:
    monkeypatch.setenv("ARCHMORPH_DAILY_TOKENS", str(RESERVED))
    configured = DailyUsage.configured()
    assert configured is not None
    return configured


def test_exact_reservation_fits_and_actual_usage_is_saved(blobs: Blobs, budget: DailyUsage) -> None:
    day, reserved = budget.reserve(RESERVED)
    assert (day, reserved) == (NOW.date(), Usage(1, RESERVED))
    assert budget.reconcile(day, RESERVED, 49) == blobs.usage() == Usage(1, 49)
    with pytest.raises(LimitReached) as error:
        budget.reserve(RESERVED)
    assert error.value.retry_after == 18
    assert blobs.usage() == Usage(1, 49)


def test_under_limit_reuses_released_capacity(
    monkeypatch: pytest.MonkeyPatch, blobs: Blobs
) -> None:
    monkeypatch.setenv("ARCHMORPH_DAILY_TOKENS", str(RESERVED + 50))
    budget = DailyUsage.configured()
    assert budget is not None
    for _ in range(2):
        day, _ = budget.reserve(RESERVED)
        budget.reconcile(day, RESERVED, 49)
    assert blobs.usage() == Usage(2, 98)


def test_in_flight_call_settles_against_its_original_day(blobs: Blobs, budget: DailyUsage) -> None:
    day, _ = budget.reserve(RESERVED)
    blobs.now = datetime(2027, 1, 1, tzinfo=UTC)
    budget.reconcile(day, RESERVED, 49)
    next_day, _ = budget.reserve(RESERVED)
    assert next_day == blobs.now.date()
    budget.reconcile(next_day, RESERVED, 49)
    assert blobs.usage(NOW.date()) == blobs.usage(blobs.now.date()) == Usage(1, 49)


def test_midnight_during_reservation_charges_the_new_day(
    monkeypatch: pytest.MonkeyPatch, blobs: Blobs, budget: DailyUsage
) -> None:
    original_save = DailyUsage._save
    midnight = datetime(2027, 1, 1, tzinfo=UTC)

    def save(budget: DailyUsage, day: date, usage: Usage, etag: str | None) -> bool:
        saved = original_save(budget, day, usage, etag)
        blobs.now = midnight
        return saved

    monkeypatch.setattr(DailyUsage, "_save", save)
    day, _ = budget.reserve(RESERVED)
    assert day == midnight.date()
    budget.reconcile(day, RESERVED, 49)
    assert blobs.usage(NOW.date()) == Usage(0, 0)
    assert blobs.usage(midnight.date()) == Usage(1, 49)


def test_concurrent_calls_cannot_both_reserve(blobs: Blobs, budget: DailyUsage) -> None:
    blobs.race = Barrier(2)

    def attempt() -> bool:
        try:
            day, _ = budget.reserve(RESERVED)
        except LimitReached:
            return False
        budget.reconcile(day, RESERVED, 49)
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: attempt(), range(2))) == [False, True]
    assert blobs.conflicts == 1
    assert blobs.usage() == Usage(1, 49)


def test_unreconciled_reservation_keeps_its_charge(blobs: Blobs, budget: DailyUsage) -> None:
    budget.reserve(RESERVED)
    with pytest.raises(LimitReached):
        budget.reserve(RESERVED)
    assert blobs.usage() == Usage(1, RESERVED)


def test_unavailable_storage_prevents_reservation(blobs: Blobs, budget: DailyUsage) -> None:
    blobs.denied_write = True
    with pytest.raises(UsageUnavailable):
        budget.reserve(RESERVED)
    assert not blobs.data


def test_unavailable_reconciliation_preserves_the_charge(blobs: Blobs, budget: DailyUsage) -> None:
    day, _ = budget.reserve(RESERVED)
    blobs.denied_update = True
    with pytest.raises(UsageUnavailable):
        budget.reconcile(day, RESERVED, 49)
    assert blobs.usage() == Usage(1, RESERVED)


def test_no_address_disables_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ARCHMORPH_USAGE_BLOB", raising=False)
    assert DailyUsage.configured() is None


def test_storage_uses_managed_identity_and_fails_closed_on_network_error(
    monkeypatch: pytest.MonkeyPatch,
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
    budget = DailyUsage.configured()
    assert budget is not None
    day = datetime.now(UTC).date()
    with pytest.raises(UsageUnavailable):
        budget._load(day)
    assert calls == [
        ("example.blob.core.windows.net", 5),
        "https://storage.azure.com/.default",
        ("GET", f"/usage/daily-{day}.json", "Bearer " + placeholder),
    ]


def test_limit_message_across_channels(monkeypatch: pytest.MonkeyPatch) -> None:
    from a2a.client import A2ACardResolver, ClientConfig, create_client
    from a2a.types import Message, Part, Role, SendMessageRequest, TaskState
    from google.protobuf.json_format import MessageToDict, ParseDict  # type: ignore[import-untyped]
    from google.protobuf.struct_pb2 import Value  # type: ignore[import-untyped]

    def raise_limit(*args: object) -> str:
        raise models.ModelError(LIMIT_MESSAGE, retry_after=18, status=429)

    monkeypatch.setattr(models, "read", raise_limit)
    app = create_app()
    data = {"text": "An application."}
    with TestClient(app) as rest:
        for path in ("/api/capture/description", "/api/design"):
            result = rest.post(path, json=data)
            assert result.status_code == 429
            assert result.json()["detail"] == LIMIT_MESSAGE
            assert result.headers["Retry-After"] == "18"
        assert (
            rest.post(
                "/api/capture/terraform",
                json={"files": {"main.tf": 'resource "aws_instance" "vm" {}'}},
            ).status_code
            == 200
        )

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
