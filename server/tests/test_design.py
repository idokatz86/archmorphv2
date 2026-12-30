import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anyio
import httpx
import openai
import pytest
from fastapi.testclient import TestClient
from mcp import Client

from archmorph import models
from archmorph.app import create_app
from archmorph.design import MAX_CURRENT, MAX_PARTS, PATTERNS, clouds_in, types_for
from archmorph.mcp_server import server

WISH = "Create an agent factory on Azure with a connection to our data centre"


def part(key: str, kind: str, **fields: Any) -> dict[str, Any]:
    name = key.replace("-", " ").capitalize()
    return (
        {"id": key, "name": name, "type": kind, "area": "Network", "region": None, "engine": None}
        | {"reason": f"The system needs {key}."}
        | fields
    )


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(tmp_path / "missing"))


@pytest.fixture
def answer() -> dict[str, Any]:
    return {
        "title": "Agent platform",
        "summary": "Agents reach company tools through a gateway.",
        "parts": [
            part("a", "azurerm_api_management", name="Agent gateway"),
            part("b", "archmorph_on_premises", name="Company tools", area="Company data centre"),
        ],
        "links": [
            {"source": "a", "target": "b", "kind": "sends_to", "reason": "Calls to tools"},
            {"source": "a", "target": "b", "kind": "sends_to", "reason": "The same again"},
            {"source": "a", "target": "a", "kind": "needs", "reason": "Itself"},
            {"source": "a", "target": "missing", "kind": "needs", "reason": "Not there"},
        ],
        "assumptions": ["One region."],
        "questions": [
            {"question": "Which link?", "options": ["VPN", "ExpressRoute"], "chosen": "VPN"},
            {"question": "No choice?", "options": ["Yes"], "chosen": "Yes"},
            {"question": "Which size?", "options": ["Small", "Large"], "chosen": "Other"},
        ],
    }


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch, answer: dict[str, Any]) -> list[SimpleNamespace]:
    made: list[SimpleNamespace] = []

    def read(role: str, instructions: str, content: Any, schema: Any) -> str:
        text = content[0]["text"]
        made.append(SimpleNamespace(role=role, instructions=instructions, text=text, schema=schema))
        return json.dumps(answer)

    monkeypatch.setattr(models, "read", read)
    return made


def test_a_wish_becomes_a_design_that_is_marked_as_a_proposal(
    client: TestClient, calls: list[SimpleNamespace]
) -> None:
    response = client.post("/api/design", json={"text": WISH})

    assert response.status_code == 200
    body = response.json()
    assert [(n["id"], n["kind"], n["provider"], n["area"]) for n in body["nodes"]] == [
        ("agent-gateway", "azurerm_api_management", "azure", "Network"),
        ("company-tools", "archmorph_on_premises", "other", "Company data centre"),
    ]
    assert {n["evidence"]["status"] for n in body["nodes"]} == {"proposed"}
    # The same link twice, a link to itself and a link to nothing are left out.
    [link] = body["connections"]
    assert (link["source"], link["target"]) == ("agent-gateway", "company-tools")
    assert (link["kind"], link["kind_status"]) == ("sends_to", "proposed")
    # A question needs two options, and one of them must be what the design does now.
    assert [q["question"] for q in body["design"]["questions"]] == ["Which link?"]
    assert calls[0].role == "design"
    for path in ("/api/ship", "/api/report"):
        graph = {"nodes": body["nodes"], "connections": body["connections"]}
        assert client.post(path, json={"graph": graph}).status_code == 200


def test_the_model_only_gets_types_and_building_blocks_of_the_named_cloud(
    client: TestClient, calls: list[SimpleNamespace]
) -> None:
    client.post("/api/design", json={"text": "Create an agent platform on AWS"})

    types = calls[0].schema["$defs"]["ModelPart"]["properties"]["type"]["enum"]
    assert {"aws_lambda_function", "aws_rds_cluster"} <= set(
        types
    ) and "archmorph_on_premises" in types
    assert not [kind for kind in types if kind.startswith(("azurerm_", "google_"))]
    titles = {p.title for p in PATTERNS if p.cloud == "aws"}
    assert all(title in calls[0].instructions for title in titles)
    assert not [p.title for p in PATTERNS if p.cloud == "gcp" and p.title in calls[0].instructions]


@pytest.mark.parametrize(
    ("text", "clouds"),
    [
        ("an agent platform", ["azure"]),
        ("Move from AWS to Google Cloud", ["aws", "gcp"]),
        ("לתכנן מערכת ב-Azure", ["azure"]),
        ("a lawsuit tracker", ["azure"]),
    ],
)
def test_clouds_in_a_wish(text: str, clouds: list[str]) -> None:
    assert clouds_in(text) == clouds


def test_a_change_sends_the_current_design_and_keeps_its_clouds(
    client: TestClient, calls: list[SimpleNamespace]
) -> None:
    current = client.post("/api/design", json={"text": WISH}).json()
    graph = {"nodes": current["nodes"], "connections": current["connections"]}
    body = {"text": "A platform on AWS", "change": "Use ExpressRoute", "current": graph}

    assert client.post("/api/design", json=body).status_code == 200
    assert "agent-gateway" in calls[1].text and "Use ExpressRoute" in calls[1].text
    assert (
        "azurerm_api_management"
        in calls[1].schema["$defs"]["ModelPart"]["properties"]["type"]["enum"]
    )

    graph["nodes"] = [current["nodes"][0] | {"id": f"n{i}"} for i in range(MAX_CURRENT + 1)]
    graph["connections"] = []
    assert client.post("/api/design", json=body).status_code == 422
    assert len(calls) == 2


def test_a_change_keeps_what_is_known_about_the_parts_that_stay(
    client: TestClient, calls: list[SimpleNamespace], answer: dict[str, Any]
) -> None:
    def known(key: str, kind: str, **fields: Any) -> dict[str, Any]:
        evidence = {"source": "main.tf:3", "status": "stated"}
        base = {"id": key, "name": "Orders", "kind": kind, "provider": "aws", "evidence": evidence}
        return base | fields

    engine = [{"name": "engine", "value": "mysql", "source": "main.tf:4"}]
    turned = {"id": "orders", "source": "db", "target": "x", "kind": "needs"} | {
        "evidence": {"source": "a person", "status": "stated"}
    }
    current = {
        "nodes": [
            known("db", "aws_rds_cluster", region="eu-west-1", zones=["a", "b"], settings=engine),
            known("x", "some_unknown_type", name="A" * 200),
        ],
        "connections": [turned],
    }
    answer["parts"] = [
        part("x", "some_unknown_type", name="A" * 200, region="eu-west-2"),
        part("db", "aws_rds_cluster", name="Orders", region=None),
        part("new", "aws_sqs_queue", name="Orders"),
    ]
    answer["links"] = [
        {"source": "db", "target": "x", "kind": "needs", "reason": "Stays"},
        {"source": "x", "target": "db", "kind": "needs", "reason": "New"},
    ]
    notes = {"title": "T", "summary": "S", "assumptions": ["Seven days of backups"]} | {
        "questions": [{"question": "Which access?", "options": ["Read", "Write"], "chosen": "Read"}]
    }
    body = {"text": "A shop on AWS", "change": "Add a queue", "current": current, "notes": notes}

    result = client.post("/api/design", json=body).json()

    nodes = {n["id"]: n for n in result["nodes"]}
    # A link already has the ID "orders", so the new part gets another one.
    assert set(nodes) == {"db", "x", "orders-2"}
    assert nodes["db"]["settings"][0]["value"] == "mysql"
    assert nodes["db"]["zones"] == ["a", "b"]
    # A new place is a proposal, not something that was read.
    assert (nodes["x"]["name"], nodes["x"]["evidence"]["status"]) == ("A" * 200, "proposed")
    assert (nodes["db"]["region"], nodes["db"]["evidence"]["status"]) == ("eu-west-1", "stated")
    links = {k["id"]: (k["source"], k["evidence"]["status"]) for k in result["connections"]}
    assert links == {"orders": ("db", "stated"), "x->db (needs)": ("x", "proposed")}
    assert "Seven days of backups" in calls[0].text and '"Which access?": "Read"' in calls[0].text


@pytest.mark.parametrize(
    ("parts", "status"),
    [
        ([], 422),
        ([part("a", "aws_lambda_function")], 503),
        ([part("a", "azurerm_key_vault"), part("a", "azurerm_key_vault")], 503),
        ([part(f"p{i}", "azurerm_key_vault") for i in range(MAX_PARTS + 1)], 503),
        ([part("a", "azurerm_key_vault", reason=" ")], 503),
    ],
)
def test_answers_that_are_no_design(
    client: TestClient,
    calls: list[SimpleNamespace],
    answer: dict[str, Any],
    parts: list[dict[str, Any]],
    status: int,
) -> None:
    answer["parts"] = parts
    assert client.post("/api/design", json={"text": WISH}).status_code == status


def test_text_that_the_safety_filter_blocks_says_so(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(**_: Any) -> None:
        request = httpx.Request("POST", "https://example.com")
        raise openai.BadRequestError(
            "blocked",
            response=httpx.Response(400, request=request),
            body={"code": "content_filter"},
        )

    class FakeOpenAI:
        def __init__(self, **_: Any) -> None:
            self.responses = SimpleNamespace(create=refuse)

        def __enter__(self) -> FakeOpenAI:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    monkeypatch.setenv("ARCHMORPH_MODEL_ENDPOINT", "https://example.com")
    monkeypatch.setattr(models, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(models, "token_provider", lambda: lambda: "token")

    response = client.post("/api/design", json={"text": WISH})

    assert response.status_code == 422
    assert "safety filter" in response.json()["detail"]


def test_the_engine_of_a_database_is_kept_and_can_be_changed(
    client: TestClient, calls: list[SimpleNamespace], answer: dict[str, Any]
) -> None:
    answer["parts"] = [
        part("db", "aws_db_instance", engine="mysql"),
        part("vault", "aws_kms_key", engine="mysql"),
    ]
    answer["links"] = []
    design = client.post("/api/design", json={"text": "A MySQL shop on AWS"}).json()
    assert [n.get("settings", [])[:1] and n["settings"][0]["value"] for n in design["nodes"]] == [
        "mysql",
        [],
    ]

    graph = {"nodes": design["nodes"], "connections": []}
    answer["parts"] = [part("db", "aws_db_instance", engine="postgres")]
    body = {"text": "A shop on AWS", "change": "Use PostgreSQL", "current": graph}
    public = {"name": "public_access", "value": True, "source": "main.tf:9"}
    graph["nodes"][0]["settings"].append(public)
    changed = client.post("/api/design", json=body).json()
    assert '"engine": "mysql"' in calls[1].text
    assert [s["value"] for s in changed["nodes"][0]["settings"]] == [True, "postgres"]
    # Other settings cannot be changed here, and the answer says so.
    assert "recorded settings were kept" in changed["warnings"][0]


def test_agent_parts_belong_to_the_cloud_and_gateways_count_in_the_attack_test(
    client: TestClient, calls: list[SimpleNamespace], answer: dict[str, Any]
) -> None:
    answer["parts"] = [
        part("agent", "aws_bedrockagentcore_agent_runtime"),
        part("identity", "archmorph_agent_identity"),
        part("gateway", "aws_bedrockagentcore_gateway"),
        part("sap", "archmorph_on_premises"),
    ]
    answer["links"] = [
        {"source": "agent", "target": "gateway", "kind": "sends_to", "reason": "Tools"},
        {"source": "gateway", "target": "sap", "kind": "sends_to", "reason": "Orders"},
    ]
    design = client.post("/api/design", json={"text": "Agents on AWS that use SAP"}).json()
    assert [n["provider"] for n in design["nodes"]] == ["aws", "aws", "aws", "other"]

    graph = {"nodes": design["nodes"], "connections": design["connections"]}
    body = {"graph": graph, "node_id": "agent"}
    reached = client.post("/api/stress/compromise", json=body).json()["reachable"]
    assert {r["node_id"]: r["crosses_tool_gateway"] for r in reached} == {
        "agent": False,
        "gateway": True,
        "sap": True,
    }


def test_a_large_design_can_be_changed(
    client: TestClient, calls: list[SimpleNamespace], answer: dict[str, Any]
) -> None:
    node = client.post("/api/design", json={"text": WISH}).json()["nodes"][0]
    ids = [f"p{i}" for i in range(MAX_PARTS + 1)]
    graph = {"nodes": [node | {"id": key} for key in ids], "connections": []}
    answer["parts"] = [part(key, "azurerm_api_management") for key in ids]
    body = {"text": WISH, "change": "Rename", "current": graph}
    assert client.post("/api/design", json=body).status_code == 200


def test_an_agent_can_design_and_change_over_mcp(calls: list[SimpleNamespace]) -> None:
    async def exercise() -> None:
        async with Client(server) as mcp:
            first = await mcp.call_tool("design_system", {"text": WISH})
            assert not first.is_error and first.structured_content is not None
            output = first.structured_content
            assert output["design"]["title"] == "Agent platform"
            size = {"name": "size", "value": "large", "source": "main.tf:9"}
            output["graph"]["nodes"][0] |= {"id": "a", "settings": [size]}
            output["graph"]["connections"] = []
            again = {"text": WISH, "change": "Add a site", "current": output["graph"]}
            second = await mcp.call_tool("design_system", again | {"notes": output["design"]})
            assert not second.is_error
            assert "Open question: Which link?" in str(second.content)
            assert "recorded settings were kept" in str(second.content)

    anyio.run(exercise)
    assert "Add a site" in calls[1].text


@pytest.mark.parametrize("pattern", PATTERNS, ids=lambda pattern: pattern.id)
def test_building_blocks_only_use_types_that_a_design_may_use(pattern: Any) -> None:
    names = {item.name for item in pattern.parts}

    assert {item.type for item in pattern.parts} <= set(types_for([pattern.cloud]))
    assert {end for link in pattern.links for end in (link[0], link[2])} <= names
    assert all(q.default in q.options for q in pattern.questions)
