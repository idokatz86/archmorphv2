import json
from itertools import pairwise
from time import perf_counter
from typing import Any, cast
from uuid import uuid4

import anyio
import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.types import TextContent

from archmorph.app import create_app
from archmorph.capture import CaptureError, capture_terraform
from archmorph.graph import (
    MAX_CONNECTIONS,
    MAX_ID_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NODES,
    MAX_SOURCE_LENGTH,
    MAX_ZONES,
    link_id,
)
from archmorph.mcp_server import server

EVIDENCE = {"source": "test", "status": "observed"}


def node(node_id: str, **fields: Any) -> dict[str, Any]:
    return {
        "id": node_id,
        "name": "Part",
        "kind": "aws_instance",
        "provider": "aws",
        "evidence": EVIDENCE,
        **fields,
    }


def link(link_id: str, source: str, target: str) -> dict[str, Any]:
    return {"id": link_id, "source": source, "target": target, "evidence": EVIDENCE}


def long_id(index: int, width: int = MAX_ID_LENGTH) -> str:
    return f"n{index}".ljust(width, "x")


def chain(count: int, *, circle: bool = False, width: int = MAX_ID_LENGTH) -> dict[str, Any]:
    ids = [long_id(i, width) for i in range(count)]
    links = [link(f"c{i}".ljust(width, "y"), ids[i], ids[i + 1]) for i in range(count - 1)]
    if circle:
        links.append(link("back".ljust(width, "y"), ids[-1], ids[0]))
    return {"nodes": [node(node_id) for node_id in ids], "connections": links}


def json_size(value: str) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode()) - 2


def parts(count: int) -> dict[str, Any]:
    return {"nodes": [node(f"n{i}") for i in range(count)]}


def links(count: int) -> dict[str, Any]:
    return {
        "nodes": [node("a"), node("b")],
        "connections": [link(f"l{i}", "a", "b") for i in range(count)],
    }


def named(length: int) -> dict[str, Any]:
    return {"nodes": [node("a", name="n" * length)]}


def zoned(count: int) -> dict[str, Any]:
    return {"nodes": [node("a", zones=[f"z{i}" for i in range(count)])]}


LIMITS = [
    pytest.param(parts, MAX_NODES, "A design can have at most 2,000 parts", id="parts"),
    pytest.param(links, MAX_CONNECTIONS, "A design can have at most 5,000 links", id="links"),
    pytest.param(
        named, MAX_NAME_LENGTH, "The name field can have at most 200 characters", id="text"
    ),
    pytest.param(zoned, MAX_ZONES, "A part can have at most 10 zones", id="zones"),
]


def refusal(limit: str, count: int) -> str:
    return f"{limit}; this one has {count:,}"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.mark.parametrize(("build", "limit", "message"), LIMITS)
def test_rest_accepts_the_limit_and_refuses_one_more(
    client: TestClient, build: Any, limit: int, message: str
) -> None:
    assert client.post("/api/ship", json={"graph": build(limit)}).status_code == 200

    response = client.post("/api/ship", json={"graph": build(limit + 1)})

    assert response.status_code == 422
    assert response.json()["detail"] == refusal(message, limit + 1)


@pytest.mark.parametrize(
    ("graph", "message"),
    [
        (
            {"nodes": [node("a", zones=["z" * 101])]},
            "A zone name can have at most 100 characters; this one has 101",
        ),
        (
            {"nodes": [node("\u00e9" * 129)]},
            "The id field can have at most 256 bytes; this one has 258",
        ),
    ],
)
def test_rest_refuses_long_zone_names_and_ids(
    client: TestClient, graph: dict[str, Any], message: str
) -> None:
    response = client.post("/api/ship", json={"graph": graph})

    assert response.status_code == 422
    assert response.json()["detail"] == message


@pytest.mark.parametrize(("build", "limit", "message"), LIMITS)
def test_mcp_accepts_the_limit_and_refuses_one_more_with_the_same_sentence(
    build: Any, limit: int, message: str
) -> None:
    async def exercise() -> None:
        async with Client(server) as mcp:
            result = await mcp.call_tool("export_terraform", {"graph": build(limit)})
            assert not result.is_error
            result = await mcp.call_tool("export_terraform", {"graph": build(limit + 1)})
            assert result.is_error
            assert [item.text for item in result.content if isinstance(item, TextContent)] == [
                refusal(message, limit + 1)
            ]

    anyio.run(exercise)


@pytest.mark.parametrize(("build", "limit", "message"), LIMITS)
def test_a2a_accepts_the_limit_and_refuses_one_more_with_the_same_sentence(
    build: Any, limit: int, message: str
) -> None:
    app = create_app()

    async def exercise() -> None:
        from a2a.client import A2ACardResolver, ClientConfig, create_client
        from a2a.types import Message, Part, Role, SendMessageRequest, TaskState
        from google.protobuf.json_format import MessageToDict, ParseDict  # type: ignore[import-untyped]
        from google.protobuf.struct_pb2 import Value  # type: ignore[import-untyped]

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http_client:
            card = await A2ACardResolver(http_client, "http://localhost:8000").get_agent_card()
            a2a = await create_client(card, ClientConfig(httpx_client=http_client, streaming=False))

            async def send(graph: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
                data = {"skill": "export_terraform", "input": {"graph": graph}}
                message = Message(
                    role=Role.ROLE_USER,
                    message_id=uuid4().hex,
                    parts=[Part(data=ParseDict(data, Value()))],
                )
                responses = [
                    response
                    async for response in a2a.send_message(SendMessageRequest(message=message))
                ]
                task = cast(Any, responses[0].task)
                artifact = cast(dict[str, Any], MessageToDict(task.artifacts[0].parts[0].data))
                return task.status.state, artifact

            async with a2a:
                state, _ = await send(build(limit))
                assert state == TaskState.TASK_STATE_COMPLETED
                state, artifact = await send(build(limit + 1))
                assert state == TaskState.TASK_STATE_FAILED
                assert artifact["error"] == refusal(message, limit + 1)

    anyio.run(exercise)


def terraform_parts(count: int) -> dict[str, str]:
    return {"main.tf": "".join(f'resource "aws_instance" "r{i}" {{}}\n' for i in range(count))}


def terraform_links(count: int) -> dict[str, str]:
    targets = 50
    blocks = [f'resource "aws_instance" "t{j}" {{}}\n' for j in range(targets)]
    for i in range(count // targets):
        refs = ", ".join(f"aws_instance.t{j}" for j in range(targets))
        blocks.append(f'resource "aws_instance" "s{i}" {{\n  depends_on = [{refs}]\n}}\n')
    for i in range(count % targets):
        blocks.append(f'resource "aws_instance" "x{i}" {{\n  depends_on = [aws_instance.t0]\n}}\n')
    return {"main.tf": "".join(blocks)}


def terraform_named(length: int) -> dict[str, str]:
    return {"main.tf": f'resource "aws_instance" "{"n" * length}" {{}}\n'}


def terraform_zoned(count: int) -> dict[str, str]:
    zones = ", ".join(f'"us-east-1{chr(97 + i)}"' for i in range(count))
    return {"main.tf": f'resource "aws_instance" "vm" {{\n  availability_zones = [{zones}]\n}}\n'}


@pytest.mark.parametrize(
    ("build", "limit", "message"),
    [
        pytest.param(terraform_parts, *LIMITS[0].values[1:], id="parts"),
        pytest.param(terraform_links, *LIMITS[1].values[1:], id="links"),
        pytest.param(terraform_named, *LIMITS[2].values[1:], id="text"),
        pytest.param(terraform_zoned, *LIMITS[3].values[1:], id="zones"),
    ],
)
def test_terraform_capture_accepts_the_limit_and_refuses_one_more(
    client: TestClient, build: Any, limit: int, message: str
) -> None:
    capture_terraform(build(limit))
    with pytest.raises(CaptureError) as error:
        capture_terraform(build(limit + 1))
    assert str(error.value) == refusal(message, limit + 1)

    response = client.post("/api/capture/terraform", json={"files": build(limit + 1)})
    assert response.status_code == 422
    assert response.json()["detail"] == refusal(message, limit + 1)


def test_link_ids_are_kept_when_they_fit_and_hashed_when_too_long() -> None:
    assert link_id("a -> b") == "a -> b"
    fits = "x" * MAX_ID_LENGTH
    assert link_id(fits) == fits

    long = "\u00e9" * 200
    shortened = link_id(long)
    assert shortened == link_id(long)
    assert shortened != link_id(long + "x")
    assert json_size(shortened) < 100
    assert shortened.startswith("\u00e9" * 32 + "~")


def test_terraform_capture_shortens_a_link_between_long_addresses() -> None:
    name_a, name_b = "a" * 200, "b" * 200
    graph = capture_terraform(
        {
            "main.tf": f'resource "aws_instance" "{name_a}" {{}}\n'
            f'resource "aws_instance" "{name_b}" {{\n  depends_on = [aws_instance.{name_a}]\n}}\n'
        }
    )

    [connection] = graph.connections
    assert connection.id == link_id(f"aws_instance.{name_b} -> aws_instance.{name_a}")
    assert json_size(connection.id) <= MAX_ID_LENGTH
    assert (connection.source, connection.target) == (
        f"aws_instance.{name_b}",
        f"aws_instance.{name_a}",
    )


def test_agent_ready_shortens_links_from_a_part_with_a_long_id(client: TestClient) -> None:
    runtime = "r".ljust(MAX_ID_LENGTH, "x")
    graph = {"nodes": [node(runtime, kind="archmorph_agent_runtime")]}

    response = client.post("/api/morph/agent-ready", json={"graph": graph, "cloud": "aws"})

    assert response.status_code == 200
    connections = response.json()["graph"]["connections"]
    assert len(connections) == 6
    assert all(json_size(item["id"]) <= MAX_ID_LENGTH for item in connections)
    assert len({item["id"] for item in connections}) == 6


@pytest.mark.parametrize(
    ("graph", "message"),
    [
        (parts(MAX_NODES), "A design can have at most 2,000 parts; this one has 2,006"),
        (
            {
                "nodes": [
                    node("identity", kind="archmorph_agent_identity", provider="aws"),
                    node("memory", kind="archmorph_memory", provider="aws"),
                    *(
                        node(f"r{i}", kind="archmorph_agent_runtime", provider="aws")
                        for i in range(1_000)
                    ),
                ],
                "connections": [
                    link(f"{i}-{target}", source=f"r{i}", target=target)
                    for i in range(1_000)
                    for target in ("identity", "memory")
                ],
            },
            "A design can have at most 5,000 links; this one has 5,001",
        ),
    ],
)
def test_agent_ready_refuses_a_result_over_the_limits(
    client: TestClient, graph: dict[str, Any], message: str
) -> None:
    response = client.post("/api/morph/agent-ready", json={"graph": graph, "cloud": "aws"})

    assert response.status_code == 422
    assert response.json()["detail"] == message


def test_moving_a_part_with_the_longest_id_and_name_keeps_a_valid_source(
    client: TestClient,
) -> None:
    node_id = "n".ljust(MAX_ID_LENGTH, "x")
    name = "p" * MAX_NAME_LENGTH
    graph = {"nodes": [node(node_id, name=name)]}

    response = client.post("/api/morph/cloud", json={"graph": graph, "target_cloud": "gcp"})

    assert response.status_code == 200
    source = response.json()["graph"]["nodes"][0]["evidence"]["source"]
    assert len(source) == MAX_SOURCE_LENGTH
    assert source.startswith(f"Node {node_id} (ppp")
    assert "p\u2026; aws_instance); catalog capability " in source


def test_moving_a_part_with_a_short_name_keeps_the_full_source(client: TestClient) -> None:
    response = client.post(
        "/api/morph/cloud", json={"graph": {"nodes": [node("vm")]}, "target_cloud": "gcp"}
    )

    source = response.json()["graph"]["nodes"][0]["evidence"]["source"]
    assert source.startswith("Node vm (Part; aws_instance); catalog capability ")
    assert "\u2026" not in source


def test_long_paths_are_shortened_and_short_paths_are_unchanged(client: TestClient) -> None:
    names = [f"p{i:02}" for i in range(22)]
    graph = {
        "nodes": [node(name) for name in names],
        "connections": [link(f"{s}{t}", s, t) for s, t in pairwise(names)],
    }

    failure = client.post(
        "/api/stress/failure",
        json={"graph": graph, "failure": {"type": "node", "value": names[-1]}},
    ).json()
    effects = {effect["node_id"]: effect for effect in failure["affected"]}
    assert effects["p02"] == {"node_id": "p02", "status": "failed", "path": names[:1:-1]}
    assert effects["p01"] == {
        "node_id": "p01",
        "status": "failed",
        "path": [*reversed(names[12:]), *reversed(names[1:11])],
        "path_shortened": True,
    }

    compromise = client.post(
        "/api/stress/compromise", json={"graph": graph, "node_id": names[0]}
    ).json()
    reach = {item["node_id"]: item for item in compromise["reachable"]}
    assert "path_shortened" not in reach["p19"]
    assert reach["p19"]["path"] == names[:20]
    assert reach["p20"]["path"] == [*names[:10], *names[11:21]]
    assert reach["p20"]["path_shortened"] is True
    assert reach["p21"]["steps"] == 21


@pytest.mark.parametrize(
    ("width", "most"),
    [(MAX_ID_LENGTH, 12_000_000), (60, 5_000_000)],
    ids=["longest-ids", "60-character-ids"],
)
@pytest.mark.parametrize("circle", [False, True])
def test_largest_design_answers_are_fast_and_small(
    client: TestClient, circle: bool, width: int, most: int
) -> None:
    graph = chain(MAX_NODES, circle=circle, width=width)
    first, last = long_id(0, width), long_id(MAX_NODES - 1, width)
    requests = [
        ("/api/stress/failure", {"graph": graph, "failure": {"type": "node", "value": last}}),
        ("/api/stress/compromise", {"graph": graph, "node_id": first}),
        ("/api/stress/traffic", {"graph": graph, "node_id": first, "multiplier": 2.0}),
        ("/api/ship", {"graph": graph}),
        ("/api/compare", {"before": graph, "after": chain(MAX_NODES - 1, width=width)}),
    ]
    for path, body in requests:
        start = perf_counter()
        response = client.post(path, json=body)
        elapsed = perf_counter() - start

        assert response.status_code == 200, path
        assert elapsed < 5, path
        if "stress" in path:
            assert len(response.content) < most, path
