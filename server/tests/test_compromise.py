from time import perf_counter

import pytest
from fastapi.testclient import TestClient

from archmorph.app import create_app
from archmorph.compromise import LIMITS, analyze_compromise
from archmorph.graph import Connection, Evidence, Graph, LinkKind, Mark, Node

EVIDENCE = Evidence(source="test", status="observed")


def node(node_id: str, kind: str = "aws_lambda_function") -> Node:
    return Node(
        id=node_id,
        name=node_id,
        kind=kind,
        provider="aws",
        evidence=EVIDENCE,
    )


def edge(source: str, target: str, kind: LinkKind = "needs") -> Connection:
    return Connection(
        id=f"{source}->{target}", source=source, target=target, evidence=EVIDENCE, kind=kind
    )


def test_paths_are_shortest_stable_and_follow_dependency_direction() -> None:
    graph = Graph(
        nodes=[node(name) for name in ("root", "a", "b", "end", "unreachable")],
        connections=[
            edge("root", "b"),
            edge("b", "end"),
            edge("root", "a"),
            edge("a", "end"),
            edge("end", "root"),
            edge("unreachable", "root"),
        ],
    )

    result = analyze_compromise(graph, "root")
    assert [(item.node_id, item.path, item.steps) for item in result.reachable] == [
        ("root", ["root"], 0),
        ("a", ["root", "a"], 1),
        ("b", ["root", "b"], 1),
        ("end", ["root", "a", "end"], 2),
    ]
    assert (
        analyze_compromise(
            Graph(nodes=list(reversed(graph.nodes)), connections=list(reversed(graph.connections))),
            "root",
        )
        == result
    )


def test_shorter_path_wins_over_lexically_earlier_longer_path() -> None:
    graph = Graph(
        nodes=[node(name) for name in ("root", "a", "b", "middle", "end")],
        connections=[
            edge("root", "a"),
            edge("a", "middle"),
            edge("middle", "end"),
            edge("root", "b"),
            edge("b", "end"),
        ],
    )

    result = analyze_compromise(graph, "root")
    end = next(item for item in result.reachable if item.node_id == "end")
    assert end.path == ["root", "b", "end"]
    assert end.steps == 2


def test_classifies_sensitive_non_sensitive_and_unknown_catalog_types() -> None:
    graph = Graph(
        nodes=[
            node("root"),
            node("bucket", "aws_s3_bucket"),
            node("unknown", "custom_service"),
        ],
        connections=[edge("root", "bucket"), edge("root", "unknown")],
    )

    result = analyze_compromise(graph, "root")
    assert {item.node_id: item.sensitivity for item in result.reachable} == {
        "root": "not_sensitive",
        "bucket": "sensitive",
        "unknown": "unknown",
    }


def test_marks_approval_and_tool_gateway_on_the_path() -> None:
    graph = Graph(
        nodes=[
            node("root"),
            node("gateway", "archmorph_tool_gateway"),
            node("approval", "archmorph_approval_step"),
            node("target", "aws_s3_bucket"),
        ],
        connections=[
            edge("root", "gateway"),
            edge("gateway", "approval"),
            edge("approval", "target"),
        ],
    )

    result = analyze_compromise(graph, "root")
    target = next(item for item in result.reachable if item.node_id == "target")
    assert target.path == ["root", "gateway", "approval", "target"]
    assert target.crosses_tool_gateway
    assert target.crosses_approval_step
    assert result.limits == LIMITS


def test_unknown_node_is_a_clear_422_problem_response() -> None:
    response = TestClient(create_app()).post(
        "/api/stress/compromise",
        json={"graph": Graph(nodes=[node("known")]).model_dump(), "node_id": "missing"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "node_id does not match any node in the graph."
    assert response.headers["content-type"] == "application/problem+json"


def test_api_accepts_graph_and_returns_compromise_paths() -> None:
    response = TestClient(create_app()).post(
        "/api/stress/compromise",
        json={
            "graph": Graph(
                nodes=[node("root"), node("target")], connections=[edge("root", "target")]
            ).model_dump(),
            "node_id": "root",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["reachable"][1]["path"] == ["root", "target"]
    assert body["reachable"][1]["steps"] == 1
    assert body["limits"] == LIMITS


def test_large_graph_finishes_under_one_second() -> None:
    nodes = [node(f"n{i:04}") for i in range(2000)]
    connections = [
        edge(f"n{i:04}", f"n{(i + offset) % 2000:04}")
        for i in range(2000)
        for offset in range(1, 3)
    ]
    graph = Graph(nodes=nodes, connections=connections)

    start = perf_counter()
    result = analyze_compromise(graph, "n0000")
    elapsed = perf_counter() - start

    assert len(result.reachable) == 2000
    assert elapsed < 1


def test_unknown_node_id_is_rejected_by_analysis() -> None:
    graph = Graph(nodes=[node("known")])
    with pytest.raises(ValueError, match="node_id does not match"):
        analyze_compromise(graph, "missing")


def test_attacker_follows_requests_and_needs_and_lists_unknown_links_as_possible() -> None:
    graph = Graph(
        nodes=[
            node("front", "aws_lb"),
            node("app", "aws_ecs_service"),
            node("db", "aws_db_instance"),
            node("subnet", "aws_subnet"),
            node("vpc", "aws_vpc"),
            node("suffix", "random_id"),
            node("behind", "aws_s3_bucket"),
            node("both", "aws_s3_bucket"),
        ],
        connections=[
            edge("front", "app", "sends_to"),
            edge("app", "db"),
            edge("front", "subnet", "placed_in"),
            edge("subnet", "vpc", "placed_in"),
            edge("app", "suffix", "unknown"),
            edge("suffix", "behind"),
            edge("front", "both", "unknown"),
            edge("db", "both"),
            edge("behind", "vpc", "placed_in"),
        ],
    )

    result = analyze_compromise(graph, "front")

    assert [item.node_id for item in result.reachable] == ["front", "app", "db", "both"]
    assert result.possible == ["behind", "suffix"]
    assert "Reach follows requests and needs" in result.limits[0]


def test_design_without_kinds_reaches_every_target_and_nothing_is_possible() -> None:
    graph = Graph(
        nodes=[node("front", "aws_lb"), node("subnet", "aws_subnet")],
        connections=[edge("front", "subnet")],
    )

    result = analyze_compromise(graph, "front")

    assert [item.node_id for item in result.reachable] == ["front", "subnet"]
    assert result.possible == []


def test_marks_make_a_part_sensitive_and_are_reported() -> None:
    marked = node("notes", "aws_lambda_function").model_copy(
        update={
            "marks": [
                Mark(name="sensitive", evidence=EVIDENCE),
                Mark(name="way_out", evidence=EVIDENCE),
            ]
        }
    )
    graph = Graph(
        nodes=[node("root"), marked, node("other")],
        connections=[edge("root", "notes"), edge("root", "other")],
    )
    result = analyze_compromise(graph, "root").model_dump(mode="json")
    found = {item["node_id"]: item for item in result["reachable"]}
    assert found["notes"]["sensitivity"] == "sensitive"
    assert found["notes"]["marks"] == ["sensitive", "way_out"]
    # Without marks the answer is as it was.
    assert "marks" not in found["other"]
    assert found["other"]["sensitivity"] == "not_sensitive"
