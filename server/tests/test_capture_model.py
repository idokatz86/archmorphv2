import base64
import json
import logging
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import openai
import pytest
from fastapi.testclient import TestClient

from archmorph import models
from archmorph.app import create_app
from archmorph.capture_model import MAX_IMAGE, graph_from_answer, model_schema
from archmorph.catalog import catalog

PNG = b"\x89PNG\r\n\x1a\nexample"
TEXT = "The application calls the database."


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(tmp_path / "missing"))


@pytest.fixture
def answer() -> dict[str, Any]:
    return {
        "nodes": [
            {
                "id": "app",
                "name": "application",
                "kind": "aws_instance",
                "quote": "application",
                "status": "observed",
            },
            {
                "id": "db",
                "name": "database",
                "kind": None,
                "quote": "database",
                "status": "inferred",
            },
        ],
        "connections": [
            {
                "source": "app",
                "target": "db",
                "quote": "application calls the database",
                "status": "observed",
            }
        ],
        "warnings": ["Database type unclear."],
    }


@pytest.fixture
def fake_model(monkeypatch: pytest.MonkeyPatch, answer: dict[str, Any]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def read(role: str, instructions: str, content: Any, schema: Any) -> str:
        calls.append(
            {"role": role, "instructions": instructions, "content": content, "schema": schema}
        )
        return json.dumps(answer)

    monkeypatch.setattr(models, "read", read)
    return calls


def test_diagram(client: TestClient, fake_model: list[dict[str, Any]]) -> None:
    response = client.post(
        "/api/capture/diagram",
        json={"name": "architecture.png", "data": base64.b64encode(PNG).decode()},
    )
    assert response.status_code == 200
    result = response.json()
    app, db = result["nodes"]
    assert (app["kind"], app["provider"]) == ("aws_instance", "aws")
    assert (db["kind"], db["provider"]) == ("unknown", "other")
    assert app["evidence"] == {"source": "architecture.png: application", "status": "observed"}
    assert db["evidence"]["status"] == "inferred"
    assert result["connections"][0]["source"] == app["id"]
    assert result["connections"][0]["target"] == db["id"]
    assert result["warnings"] == ["Database type unclear."]
    assert fake_model[0]["content"][0]["image_url"].startswith("data:image/png;base64,")


def test_description_checks_evidence(
    client: TestClient, fake_model: list[dict[str, Any]], answer: dict[str, Any]
) -> None:
    answer["nodes"][1]["quote"] = "invented quote"
    answer["nodes"][1]["status"] = "observed"
    result = client.post("/api/capture/description", json={"text": TEXT}).json()
    assert result["nodes"][0]["evidence"]["status"] == "stated"
    assert result["nodes"][1]["evidence"] == {"source": "invented quote", "status": "inferred"}
    assert result["connections"][0]["evidence"]["status"] == "stated"


def test_schema_contains_exact_catalog_types() -> None:
    schema = model_schema()
    allowed = schema["$defs"]["ModelNode"]["properties"]["kind"]["anyOf"]
    expected = {
        service.terraform_type
        for capability in catalog.capabilities
        for service in capability.services.values()
    }
    assert set(allowed[0]["enum"]) == expected
    assert allowed[1] == {"type": "null"}


def test_readable_ids_are_deterministic_and_unique() -> None:
    answer = {
        "nodes": [
            {"id": "orders", "name": "Orders DB", "kind": None, "quote": "", "status": "inferred"},
            {
                "id": "orders->duplicate",
                "name": "Orders DB",
                "kind": None,
                "quote": "",
                "status": "inferred",
            },
            {"id": "hebrew", "name": "שלום עולם", "kind": None, "quote": "", "status": "inferred"},
            {"id": "symbols", "name": "!!!", "kind": None, "quote": "", "status": "inferred"},
            {
                "id": "connection-like",
                "name": "Orders DB -> Database",
                "kind": None,
                "quote": "",
                "status": "inferred",
            },
            {
                "id": "database",
                "name": "Database",
                "kind": None,
                "quote": "",
                "status": "inferred",
            },
        ],
        "connections": [
            {"source": "orders", "target": "database", "quote": "", "status": "inferred"},
            {"source": "orders", "target": "database", "quote": "", "status": "inferred"},
        ],
        "warnings": [],
    }

    graph = graph_from_answer(json.dumps(answer), name=None, text=None)
    node_ids = [node["id"] for node in graph["nodes"]]
    connection_ids = [connection["id"] for connection in graph["connections"]]

    assert node_ids == [
        "orders-db",
        "orders-db-2",
        "שלום-עולם",
        "component",
        "orders-db-database",
        "database",
    ]
    assert connection_ids == ["orders-db->database", "orders-db->database-2"]
    assert len(set(node_ids + connection_ids)) == len(node_ids) + len(connection_ids)
    assert graph == graph_from_answer(json.dumps(answer), name=None, text=None)


def test_readable_ids_handle_many_duplicate_names_and_long_names() -> None:
    answer = {
        "nodes": [
            {
                "id": str(index),
                "name": "x" * 100,
                "kind": None,
                "quote": "",
                "status": "inferred",
            }
            for index in range(200)
        ],
        "connections": [],
        "warnings": [],
    }

    node_ids = [
        node["id"] for node in graph_from_answer(json.dumps(answer), name=None, text=None)["nodes"]
    ]

    assert node_ids[0] == "x" * 60
    assert node_ids[1] == f"{'x' * 58}-2"
    assert node_ids[-1] == f"{'x' * 56}-200"
    assert all(len(node_id) <= 60 for node_id in node_ids)
    assert len(set(node_ids)) == 200


def test_instructions_offer_catalog_services_and_main_types(
    client: TestClient, fake_model: list[dict[str, Any]]
) -> None:
    assert client.post("/api/capture/description", json={"text": TEXT}).status_code == 200
    instructions = fake_model[0]["instructions"]
    services = [
        service for capability in catalog.capabilities for service in capability.services.values()
    ]
    lines = instructions.split("Services:\n", 1)[1].splitlines()
    assert lines == [f"{service.name} = {service.terraform_type}" for service in services]
    offered_types = {line.rsplit(" = ", 1)[1] for line in lines}
    for service in services:
        for other_type in service.other_types:
            assert other_type not in offered_types
    assert (
        "including a common short name or older name, or a name that leaves out "
        "a detail of the listed one."
    ) in instructions
    assert "never choose a similar service" in instructions
    assert "component's own name" in instructions
    assert "supporting quote should include both" in instructions
    assert (
        "Add a connection only when the input shows or says that the two are connected; "
        "if they only seem related, list that as unclear instead. Use observed when shown "
        "and inferred when only the direction or a detail was concluded."
    ) in instructions


def test_alternate_catalog_type_still_accepted(
    client: TestClient, fake_model: list[dict[str, Any]], answer: dict[str, Any]
) -> None:
    alternate = next(
        service.other_types[0]
        for capability in catalog.capabilities
        for service in capability.services.values()
        if service.other_types
    )
    answer["nodes"][0]["kind"] = alternate
    response = client.post("/api/capture/description", json={"text": TEXT})
    assert response.status_code == 200
    assert response.json()["nodes"][0]["kind"] == alternate


def test_missing_node_is_removed_with_warning(
    client: TestClient, fake_model: list[dict[str, Any]], answer: dict[str, Any]
) -> None:
    answer["connections"][0]["target"] = "missing"
    result = client.post("/api/capture/description", json={"text": TEXT}).json()
    assert not result["connections"]
    assert any("missing" in warning for warning in result["warnings"])


@pytest.mark.parametrize("bad", ["invented_service", "AWS_INSTANCE"])
def test_invented_type_rejected(
    client: TestClient, fake_model: list[dict[str, Any]], answer: dict[str, Any], bad: str
) -> None:
    answer["nodes"][0]["kind"] = bad
    response = client.post("/api/capture/description", json={"text": TEXT})
    assert response.status_code == 503
    assert "nodes" not in response.json()


@pytest.mark.parametrize("field,count", [("nodes", 201), ("connections", 1001)])
def test_graph_limits(
    client: TestClient,
    fake_model: list[dict[str, Any]],
    answer: dict[str, Any],
    field: str,
    count: int,
) -> None:
    answer[field] = [answer[field][0]] * count
    assert client.post("/api/capture/description", json={"text": TEXT}).status_code == 503


def test_empty_graph_rejected(
    client: TestClient, fake_model: list[dict[str, Any]], answer: dict[str, Any]
) -> None:
    answer["nodes"] = []
    response = client.post("/api/capture/description", json={"text": TEXT})
    assert response.status_code == 422
    assert "No components" in response.json()["detail"]


@pytest.mark.parametrize("field", ["id", "name"])
def test_blank_model_component_rejected(
    client: TestClient, fake_model: list[dict[str, Any]], answer: dict[str, Any], field: str
) -> None:
    answer["nodes"][0][field] = "  "
    assert client.post("/api/capture/description", json={"text": TEXT}).status_code == 503


@pytest.mark.parametrize("field", ["source", "target"])
def test_blank_model_connection_rejected(
    client: TestClient, fake_model: list[dict[str, Any]], answer: dict[str, Any], field: str
) -> None:
    answer["connections"][0][field] = "  "
    assert client.post("/api/capture/description", json={"text": TEXT}).status_code == 503


@pytest.mark.parametrize(
    "body",
    [
        {"name": "image.png", "data": base64.b64encode(b"not an image").decode()},
        {"name": "image.png", "data": "not base64!"},
        {"name": "image.png", "data": base64.b64encode(PNG + b"x" * MAX_IMAGE).decode()},
    ],
)
def test_bad_images_rejected_before_model(
    client: TestClient, fake_model: list[dict[str, Any]], body: dict[str, str]
) -> None:
    assert client.post("/api/capture/diagram", json=body).status_code == 422
    assert fake_model == []


@pytest.mark.parametrize("text", [" ", "x" * 20001])
def test_bad_description_rejected_before_model(
    client: TestClient, fake_model: list[dict[str, Any]], text: str
) -> None:
    assert client.post("/api/capture/description", json={"text": text}).status_code == 422
    assert fake_model == []


def test_unconfigured(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ARCHMORPH_MODEL_ENDPOINT", raising=False)
    for path, body in [
        ("/api/capture/description", {"text": TEXT}),
        ("/api/capture/diagram", {"name": "image", "data": base64.b64encode(PNG).decode()}),
    ]:
        response = client.post(path, json=body)
        assert response.status_code == 503
        assert "not set up" in response.json()["detail"]
    assert client.get("/api/health").status_code == 200


def test_busy(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARCHMORPH_MODEL_ENDPOINT", "https://example.test")
    for _ in range(4):
        assert models._slots.acquire(blocking=False)
    try:
        response = client.post("/api/capture/description", json={"text": TEXT})
        assert response.status_code == 503
        assert response.headers["retry-after"]
    finally:
        for _ in range(4):
            models._slots.release()


@pytest.mark.parametrize("outcome", ["success", "timeout", "refusal", "incomplete", "throttled"])
def test_model_failures_and_safe_logs(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    answer: dict[str, Any],
    outcome: str,
) -> None:
    monkeypatch.setenv("ARCHMORPH_MODEL_ENDPOINT", "https://example.test")
    monkeypatch.setattr(models, "_token_provider", None)
    monkeypatch.setattr(
        models, "DefaultAzureCredential", lambda: SimpleNamespace(close=lambda: None)
    )
    monkeypatch.setattr(models, "get_bearer_token_provider", lambda *_: lambda: "token")
    request = httpx.Request("POST", "https://example.test")

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            assert kwargs["timeout"] == 60
            assert kwargs["max_retries"] == 1
            self.responses = self

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def create(self, **kwargs: Any) -> Any:
            assert kwargs["model"] == "capture"
            assert kwargs["store"] is False
            if outcome == "timeout":
                raise openai.APITimeoutError(request)
            if outcome == "throttled":
                raise openai.RateLimitError(
                    "private answer", response=httpx.Response(429, request=request), body=None
                )
            parts = [SimpleNamespace(type="refusal")] if outcome == "refusal" else []
            return SimpleNamespace(
                status="incomplete" if outcome == "incomplete" else "completed",
                output=[SimpleNamespace(type="message", content=parts)],
                output_text=json.dumps(answer),
                usage=SimpleNamespace(input_tokens=42, output_tokens=7),
            )

    monkeypatch.setattr(models, "OpenAI", FakeClient)
    caplog.set_level(logging.INFO)
    response = client.post("/api/capture/description", json={"text": TEXT})
    assert response.status_code == (200 if outcome == "success" else 503)
    if outcome == "throttled":
        assert response.headers["retry-after"]
    assert TEXT not in caplog.text
    assert "application" not in caplog.text
    assert "private answer" not in caplog.text
    assert "role=capture" in caplog.text


def test_credential_and_provider_reused_across_concurrent_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    credentials: list[Any] = []
    providers: list[Any] = []
    monkeypatch.setattr(models, "_token_provider", None)

    def credential() -> Any:
        instance = SimpleNamespace(close=lambda: None)
        credentials.append(instance)
        return instance

    def provider(instance: Any, scope: str) -> Any:
        assert instance is credentials[0]
        assert scope == "https://ai.azure.com/.default"

        def result() -> str:
            return "token"

        providers.append(result)
        return result

    monkeypatch.setattr(models, "DefaultAzureCredential", credential)
    monkeypatch.setattr(models, "get_bearer_token_provider", provider)
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: models.token_provider(), range(32)))
    assert len(credentials) == len(providers) == 1
    assert all(result is providers[0] for result in results)


def test_model_log_uses_uvicorn_configuration() -> None:
    script = """
import logging
import logging.config
from types import SimpleNamespace
from uvicorn.config import LOGGING_CONFIG
from archmorph import models

logging.config.dictConfig(LOGGING_CONFIG)
models.os.environ["ARCHMORPH_MODEL_ENDPOINT"] = "https://example.test"
models.token_provider = lambda: lambda: "token"
class Client:
    def __init__(self, **kwargs):
        self.responses = self
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass
    def create(self, **kwargs):
        logging.getLogger("openai").info("SDK payload")
        return SimpleNamespace(status="completed", output=[], output_text="ok",
                               usage=SimpleNamespace(input_tokens=42, output_tokens=7))
models.OpenAI = Client
models.read("capture", "private input", [], {})
"""
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    assert result.stderr.count("model role=capture input_tokens=42 output_tokens=7") == 1
    assert "result=success" in result.stderr
    assert "private input" not in result.stderr
    assert "SDK payload" not in result.stderr
