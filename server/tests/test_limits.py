from time import perf_counter
from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.types import TextContent
from pydantic import ValidationError

from archmorph import a2a_server
from archmorph.app import create_app
from archmorph.capture import CaptureError, capture_terraform
from archmorph.graph import MAX_CONNECTIONS, MAX_NODES, limit_message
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


def long_id(index: int) -> str:
    return f"n{index}".ljust(256, "x")


def chain(count: int, *, circle: bool = False) -> dict[str, Any]:
    nodes = [node(long_id(i)) for i in range(count)]
    links = [link(f"c{i}".ljust(256, "y"), long_id(i), long_id(i + 1)) for i in range(count - 1)]
    if circle:
        links.append(link("back".ljust(256, "y"), long_id(count - 1), long_id(0)))
    return {"nodes": nodes, "connections": links}


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.mark.parametrize(
    ("graph", "message"),
    [
        (
            {"nodes": [node(f"n{i}") for i in range(MAX_NODES + 1)]},
            "A design can have at most 2,000 parts; this one has 2,001",
        ),
        (
            {
                "nodes": [node("a"), node("b")],
                "connections": [link(f"l{i}", "a", "b") for i in range(MAX_CONNECTIONS + 1)],
            },
            "A design can have at most 5,000 links; this one has 5,001",
        ),
        (
            {"nodes": [node("a", name="n" * 201)]},
            "The name field can have at most 200 characters; this one has 201",
        ),
        (
            {"nodes": [node("a", zones=[f"z{i}" for i in range(11)])]},
            "A part can have at most 10 zones; this one has 11",
        ),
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
def test_rest_refuses_a_design_over_a_limit_with_one_sentence(
    client: TestClient, graph: dict[str, Any], message: str
) -> None:
    response = client.post("/api/ship", json={"graph": graph})

    assert response.status_code == 422
    assert response.json()["detail"] == message


def test_mcp_and_a2a_give_the_same_sentence() -> None:
    graph = {"nodes": [node(f"n{i}") for i in range(MAX_NODES + 1)]}
    expected = "A design can have at most 2,000 parts; this one has 2,001"

    async def exercise() -> None:
        async with Client(server) as mcp:
            result = await mcp.call_tool("export_terraform", {"graph": graph})
            assert result.is_error
            assert [item.text for item in result.content if isinstance(item, TextContent)] == [
                expected
            ]
            result = await mcp.call_tool("test_compromise", {"graph": graph, "node_id": "n0"})
            assert result.is_error
            assert [item.text for item in result.content if isinstance(item, TextContent)] == [
                expected
            ]

    anyio.run(exercise)
    with pytest.raises(ValidationError) as error:
        a2a_server._run_skill(
            "test_failure", {"graph": graph, "failure": {"type": "node", "value": "n0"}}
        )
    assert limit_message(error.value) == expected


def test_terraform_capture_refuses_a_design_over_a_limit() -> None:
    files = {
        "main.tf": "".join(f'resource "aws_instance" "r{i}" {{}}\n' for i in range(MAX_NODES + 1))
    }

    with pytest.raises(CaptureError, match="at most 2,000 parts; this one has 2,001"):
        capture_terraform(files)


def test_long_paths_are_shortened_and_short_paths_are_unchanged(client: TestClient) -> None:
    graph = {
        "nodes": [node(name) for name in "abcdefgh"],
        "connections": [link(f"{s}{t}", s, t) for s, t in zip("abcdefg", "bcdefgh", strict=True)],
    }

    failure = client.post(
        "/api/stress/failure", json={"graph": graph, "failure": {"type": "node", "value": "h"}}
    ).json()
    effects = {effect["node_id"]: effect for effect in failure["affected"]}
    assert effects["c"] == {"node_id": "c", "status": "failed", "path": list("hgfedc")}
    assert effects["a"] == {
        "node_id": "a",
        "status": "failed",
        "path": list("hgfcba"),
        "path_shortened": True,
    }

    compromise = client.post("/api/stress/compromise", json={"graph": graph, "node_id": "a"}).json()
    reach = {item["node_id"]: item for item in compromise["reachable"]}
    assert "path_shortened" not in reach["f"]
    assert reach["f"]["path"] == list("abcdef")
    assert reach["h"]["path"] == list("abcfgh")
    assert reach["h"]["path_shortened"] is True
    assert reach["h"]["steps"] == 7


@pytest.mark.parametrize("circle", [False, True])
def test_largest_design_answers_are_fast_and_small(client: TestClient, circle: bool) -> None:
    graph = chain(MAX_NODES, circle=circle)
    requests = [
        (
            "/api/stress/failure",
            {"graph": graph, "failure": {"type": "node", "value": long_id(MAX_NODES - 1)}},
        ),
        ("/api/stress/compromise", {"graph": graph, "node_id": long_id(0)}),
        ("/api/ship", {"graph": graph}),
        ("/api/compare", {"before": graph, "after": chain(MAX_NODES - 1)}),
    ]
    for path, body in requests:
        start = perf_counter()
        response = client.post(path, json=body)
        elapsed = perf_counter() - start

        assert response.status_code == 200, path
        assert elapsed < 5, path
        if "stress" in path:
            assert len(response.content) < 5_000_000, path
