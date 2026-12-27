from time import perf_counter
from typing import Literal

import pytest
from fastapi.testclient import TestClient

from archmorph.app import create_app
from archmorph.graph import Connection, Evidence, Graph, Node
from archmorph.stress import Failure, analyze_failure

EVIDENCE = Evidence(source="test", status="observed")


def node(node_id: str, *, region: str | None = None, zones: list[str] | None = None) -> Node:
    return Node(
        id=node_id,
        name=node_id,
        kind="aws_lambda_function",
        provider="aws",
        region=region,
        zones=zones or [],
        evidence=EVIDENCE,
    )


def edge(source: str, target: str) -> Connection:
    return Connection(id=f"{source}->{target}", source=source, target=target, evidence=EVIDENCE)


def test_failure_spreads_to_dependents_with_shortest_stable_paths_and_cycles() -> None:
    graph = Graph(
        nodes=[node(name) for name in ["root", "b", "a", "end", "safe"]],
        connections=[
            edge("b", "root"),
            edge("a", "root"),
            edge("end", "b"),
            edge("end", "a"),
            edge("root", "end"),
        ],
    )

    result = analyze_failure(graph, Failure(type="node", value="root"))
    assert [(item.node_id, item.status, item.path) for item in result.affected] == [
        ("a", "failed", ["root", "a"]),
        ("b", "failed", ["root", "b"]),
        ("end", "failed", ["root", "a", "end"]),
        ("root", "failed", ["root"]),
    ]
    assert (result.total, result.affected_count, result.unaffected_count, result.unknown) == (
        5,
        4,
        1,
        [],
    )

    reversed_graph = Graph(
        nodes=list(reversed(graph.nodes)), connections=list(reversed(graph.connections))
    )
    assert analyze_failure(reversed_graph, Failure(type="node", value="root")) == result


def test_zone_failure_distinguishes_failed_degraded_and_unknown() -> None:
    graph = Graph(
        nodes=[
            node("lost", zones=["zone-a"]),
            node("partial", zones=["zone-a", "zone-b"]),
            node("consumer", zones=["zone-b"]),
            node("both", zones=["zone-b"]),
            node("unknown"),
            node("known-affected"),
            node("safe", zones=["zone-b"]),
        ],
        connections=[
            edge("consumer", "partial"),
            edge("both", "partial"),
            edge("both", "lost"),
            edge("known-affected", "partial"),
        ],
    )
    result = analyze_failure(graph, Failure(type="zone", value="zone-a"))
    assert [(item.node_id, item.status, item.path) for item in result.affected] == [
        ("both", "failed", ["lost", "both"]),
        ("consumer", "degraded", ["partial", "consumer"]),
        ("known-affected", "degraded", ["partial", "known-affected"]),
        ("lost", "failed", ["lost"]),
        ("partial", "degraded", ["partial"]),
    ]
    assert result.unknown == ["known-affected", "unknown"]
    assert (result.total, result.affected_count, result.unaffected_count) == (7, 5, 1)


def test_region_failure_and_missing_region() -> None:
    graph = Graph(nodes=[node("lost", region="east"), node("unknown"), node("safe", region="west")])
    result = analyze_failure(graph, Failure(type="region", value="east"))
    assert [(item.node_id, item.status, item.path) for item in result.affected] == [
        ("lost", "failed", ["lost"])
    ]
    assert result.unknown == ["unknown"]
    assert result.unaffected_count == 1


@pytest.mark.parametrize("kind", ["node", "zone", "region"])
def test_unmatched_failure_is_an_error(kind: Literal["node", "zone", "region"]) -> None:
    graph = Graph(nodes=[node("known", region="east", zones=["zone-a"])])
    with pytest.raises(ValueError, match="does not match"):
        analyze_failure(graph, Failure(type=kind, value="missing"))


def test_api_and_validation() -> None:
    client = TestClient(create_app())
    graph = Graph(nodes=[node("known", region="east")])
    request = {"graph": graph.model_dump(), "failure": {"type": "region", "value": "east"}}
    response = client.post("/api/stress/failure", json=request)
    assert response.status_code == 200
    assert response.json() == {
        "affected": [{"node_id": "known", "status": "failed", "path": ["known"]}],
        "unknown": [],
        "total": 1,
        "affected_count": 1,
        "unaffected_count": 0,
    }

    request["failure"]["value"] = "missing"
    response = client.post("/api/stress/failure", json=request)
    assert response.status_code == 422
    assert response.json()["detail"] == "failure does not match any node"
    assert response.headers["content-type"] == "application/problem+json"

    request["failure"]["value"] = " "
    assert client.post("/api/stress/failure", json=request).status_code == 422


@pytest.mark.parametrize("zones", [[""], ["zone-a", "  "]])
def test_api_rejects_blank_zones(zones: list[str]) -> None:
    client = TestClient(create_app())
    graph = Graph(nodes=[node("known", zones=["zone-a"])])
    data = graph.model_dump()
    data["nodes"][0]["zones"] = zones

    response = client.post(
        "/api/stress/failure",
        json={"graph": data, "failure": {"type": "zone", "value": "zone-a"}},
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "body.graph.nodes.0.zones"


def test_large_graph_finishes_under_one_second() -> None:
    nodes = [node(f"n{i:04}") for i in range(2000)]
    connections = [
        edge(f"n{i:04}", f"n{(i + offset) % 2000:04}")
        for i in range(2000)
        for offset in range(1, 6)
    ]
    graph = Graph(nodes=nodes, connections=connections)
    start = perf_counter()
    result = analyze_failure(graph, Failure(type="node", value="n0000"))
    elapsed = perf_counter() - start

    assert result.affected_count == 2000
    assert elapsed < 1
