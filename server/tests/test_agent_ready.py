from copy import deepcopy
from itertools import pairwise
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient

from archmorph.agent_ready import Access, assess, morph
from archmorph.app import create_app
from archmorph.graph import Connection, Graph


def graph_data() -> dict[str, Any]:
    return {
        "nodes": [
            {
                "id": node_id,
                "name": node_id,
                "kind": "aws_s3_bucket",
                "provider": "aws",
                "evidence": {"source": "diagram", "status": "observed"},
            }
            for node_id in ("read-data", "write-data")
        ],
        "connections": [],
    }


def reachable(graph: Graph, start: str, end: str, blocked: str | None = None) -> bool:
    pending = [start]
    seen = {blocked}
    while pending:
        node = pending.pop()
        if node in seen:
            continue
        if node == end:
            return True
        seen.add(node)
        pending.extend(edge.target for edge in graph.connections if edge.source == node)
    return False


@pytest.mark.parametrize("cloud", ["aws", "azure", "gcp"])
def test_morph_adds_evidenced_parts_and_controlled_paths(cloud: Any) -> None:
    graph = Graph.model_validate(graph_data())
    original = graph.model_copy(deep=True)
    access = [
        Access(node_id="read-data", access="read"),
        Access(node_id="write-data", access="write"),
    ]

    before = assess(graph, cloud)
    result = morph(graph, cloud, access)
    after = assess(result.graph, cloud)

    assert graph == original
    assert len(before.missing) == 8
    assert before.present == []
    assert after.missing == []
    assert len(after.present) == 8
    assert len(result.added) == 8
    assert all(item.risk.startswith("ASI") and item.control for item in result.added)
    added = [node for node in result.graph.nodes if node.id not in {"read-data", "write-data"}]
    assert len(added) == 8
    assert all(
        node.kind.startswith("archmorph_")
        and node.provider == cloud
        and node.name
        and node.evidence.status == "inferred"
        and node.evidence.source
        for node in added
    )
    parts = {node.kind: node.id for node in added}
    runtime = parts["archmorph_agent_runtime"]
    gateway = parts["archmorph_tool_gateway"]
    approval = parts["archmorph_approval_step"]
    for target in ("read-data", "write-data"):
        assert reachable(result.graph, runtime, target)
        assert not reachable(result.graph, runtime, target, blocked=gateway)
        assert not any(
            edge.source == runtime and edge.target == target for edge in result.graph.connections
        )
    assert not reachable(result.graph, runtime, "write-data", blocked=approval)
    assert reachable(result.graph, runtime, "read-data", blocked=approval)
    assert all(edge.evidence.status == "inferred" for edge in result.graph.connections)

    repeated = morph(result.graph, cloud, access)
    assert repeated.graph == result.graph
    assert repeated.added == []


def test_api_returns_assessment_graph_and_added_controls() -> None:
    data = graph_data()
    request = {
        "graph": data,
        "cloud": "azure",
        "access": [{"node_id": "read-data", "access": "read"}],
    }
    response = TestClient(create_app()).post("/api/morph/agent-ready", json=request)
    assert response.status_code == 200
    body = response.json()
    assert len(body["assessment"]["missing"]) == 8
    assert len(body["graph"]["nodes"]) == 10
    assert len(body["added"]) == 8
    request["graph"] = body["graph"]
    second = TestClient(create_app()).post("/api/morph/agent-ready", json=request)
    assert second.status_code == 200
    assert second.json()["assessment"]["missing"] == []
    assert second.json()["graph"] == body["graph"]
    assert second.json()["added"] == []


@pytest.mark.parametrize(
    "access",
    [
        [{"node_id": "absent", "access": "read"}],
        [{"node_id": "read-data", "access": "delete"}],
        [
            {"node_id": "read-data", "access": "read"},
            {"node_id": "read-data", "access": "write"},
        ],
    ],
)
def test_invalid_access_is_rejected(access: list[dict[str, str]]) -> None:
    response = TestClient(create_app()).post(
        "/api/morph/agent-ready", json={"graph": graph_data(), "cloud": "aws", "access": access}
    )
    assert response.status_code == 422


def test_dependency_between_selected_nodes_is_preserved() -> None:
    graph = graph_data()
    graph["connections"].append(
        {
            "id": "existing-dependency",
            "source": "read-data",
            "target": "write-data",
            "evidence": {"source": "diagram", "status": "observed"},
            "kind": "sends_to",
            "kind_status": "stated",
        }
    )
    original = deepcopy(graph)
    response = TestClient(create_app()).post(
        "/api/morph/agent-ready",
        json={
            "graph": graph,
            "cloud": "aws",
            "access": [
                {"node_id": "read-data", "access": "read"},
                {"node_id": "write-data", "access": "write"},
            ],
        },
    )
    assert response.status_code == 200
    assert graph["connections"][0] in response.json()["graph"]["connections"]
    assert graph == original


def test_id_collisions_and_partial_existing_parts() -> None:
    data = graph_data()
    data["nodes"][0]["id"] = "archmorph_agent_runtime"
    graph = Graph.model_validate(data)
    first = morph(graph, "aws", [])
    assert len(first.added) == 8
    assert first.graph.nodes[2].id != "archmorph_agent_runtime"
    second = morph(first.graph, "aws", [])
    assert second.graph == first.graph
    assert second.added == []


def test_reuses_partial_parts_and_does_not_mutate_them() -> None:
    data = graph_data()
    data["nodes"].append(
        {
            "id": "existing-identity",
            "name": "Existing identity",
            "kind": "archmorph_agent_identity",
            "provider": "gcp",
            "evidence": {"source": "design", "status": "stated"},
        }
    )
    graph = Graph.model_validate(data)
    original = graph.model_copy(deep=True)
    assert assess(graph, "gcp").present == ["archmorph_agent_identity"]
    result = morph(graph, "gcp", [])
    assert len(result.added) == 7
    assert result.graph.nodes[2] == graph.nodes[2]
    assert graph == original
    assert morph(result.graph, "gcp", []).graph == result.graph


@pytest.mark.parametrize("provider", ["aws", "azure"])
def test_existing_direct_runtime_path_is_rejected(provider: str) -> None:
    data = graph_data()
    data["nodes"].append(
        {
            "id": "runtime",
            "name": "Existing runtime",
            "kind": "archmorph_agent_runtime",
            "provider": provider,
            "evidence": {"source": "design", "status": "stated"},
        }
    )
    data["connections"].append(
        {
            "id": "direct",
            "source": "runtime",
            "target": "read-data",
            "evidence": {"source": "diagram", "status": "observed"},
        }
    )
    response = TestClient(create_app()).post(
        "/api/morph/agent-ready",
        json={
            "graph": data,
            "cloud": "aws",
            "access": [{"node_id": "read-data", "access": "read"}],
        },
    )
    assert response.status_code == 422


def test_control_component_cannot_be_a_tool_target() -> None:
    graph = morph(Graph.model_validate(graph_data()), "aws", []).graph
    gateway = next(node for node in graph.nodes if node.kind == "archmorph_tool_gateway")
    response = TestClient(create_app()).post(
        "/api/morph/agent-ready",
        json={
            "graph": graph.model_dump(),
            "cloud": "aws",
            "access": [{"node_id": gateway.id, "access": "read"}],
        },
    )
    assert response.status_code == 422


def test_changed_access_reconciles_generated_routes() -> None:
    graph = Graph.model_validate(graph_data())
    read = [Access(node_id="read-data", access="read")]
    write = [Access(node_id="read-data", access="write")]
    first = morph(graph, "aws", read).graph
    approval = next(node.id for node in first.nodes if node.kind == "archmorph_approval_step")
    runtime = next(node.id for node in first.nodes if node.kind == "archmorph_agent_runtime")

    written = morph(first, "aws", write).graph
    assert not reachable(written, runtime, "read-data", blocked=approval)
    assert morph(written, "aws", write).graph == written

    read_again = morph(written, "aws", read).graph
    assert reachable(read_again, runtime, "read-data", blocked=approval)
    assert not any(
        edge.source == approval and edge.target == "read-data" for edge in read_again.connections
    )
    removed = morph(read_again, "aws", []).graph
    assert not reachable(removed, runtime, "read-data")
    assert morph(removed, "aws", []).graph == removed


@pytest.mark.parametrize("status", ["observed", "stated"])
def test_existing_access_is_rebuilt_from_request(status: Literal["observed", "stated"]) -> None:
    graph = morph(
        Graph.model_validate(graph_data()), "aws", [Access(node_id="read-data", access="read")]
    ).graph
    edge = next(edge for edge in graph.connections if edge.target == "read-data")
    edge.evidence.status = status
    original = graph.model_copy(deep=True)
    result = morph(graph, "aws", [Access(node_id="read-data", access="write")]).graph
    approval = next(node.id for node in result.nodes if node.kind == "archmorph_approval_step")
    routes = [edge for edge in result.connections if edge.target == "read-data"]
    assert len(routes) == 1
    assert routes[0].source == approval
    assert routes[0].evidence.status == "inferred"
    assert graph == original


def test_revoking_stated_gateway_route_removes_it() -> None:
    graph = morph(
        Graph.model_validate(graph_data()), "aws", [Access(node_id="read-data", access="read")]
    ).graph
    gateway_route = next(edge for edge in graph.connections if edge.target == "read-data")
    gateway_route.evidence.status = "stated"

    result = morph(graph, "aws", []).graph
    assert not any(edge.target == "read-data" for edge in result.connections)


def test_selected_service_dependencies_are_not_agent_targets() -> None:
    data = graph_data()
    data["nodes"] = [
        {
            "id": name,
            "name": name,
            "kind": "service",
            "provider": "aws",
            "evidence": {"source": "diagram", "status": "observed"},
        }
        for name in ("web", "api", "database", "queue")
    ]
    data["connections"] = [
        {
            "id": f"{source}-to-{target}",
            "source": source,
            "target": target,
            "evidence": {"source": "diagram", "status": "observed"},
        }
        for source, target in (("web", "api"), ("api", "database"), ("api", "queue"))
    ]
    result = morph(Graph.model_validate(data), "aws", [Access(node_id="api", access="read")])
    assert result.graph.connections[:3] == Graph.model_validate(data).connections
    assert not any(
        edge.source in {"database", "queue"} or edge.target in {"database", "queue"}
        for edge in result.graph.connections[3:]
    )


@pytest.mark.parametrize("access", ["read", "write"])
def test_paths_through_other_controls_still_require_gateway(
    access: Literal["read", "write"],
) -> None:
    graph = morph(Graph.model_validate(graph_data()), "aws", []).graph
    identity = next(node.id for node in graph.nodes if node.kind == "archmorph_agent_identity")
    graph.connections.append(
        Connection.model_validate(
            {
                "id": "bypass",
                "source": identity,
                "target": "read-data",
                "evidence": {"source": "diagram", "status": "observed"},
            }
        )
    )
    with pytest.raises(ValueError, match="bypass"):
        morph(graph, "aws", [Access(node_id="read-data", access=access)])


@pytest.mark.parametrize(
    ("mode", "with_approval", "valid"),
    [("read", False, True), ("write", False, False), ("write", True, True), (None, True, False)],
)
def test_existing_cross_cloud_control_path(
    mode: str | None, with_approval: bool, valid: bool
) -> None:
    data = graph_data()
    kinds = {
        "runtime": "archmorph_agent_runtime",
        "gateway": "archmorph_tool_gateway",
        "approval": "archmorph_approval_step",
        "identity": "archmorph_agent_identity",
    }
    data["nodes"].extend(
        {
            "id": name,
            "name": name,
            "kind": kind,
            "provider": "azure",
            "evidence": {"source": "design", "status": "stated"},
        }
        for name, kind in kinds.items()
    )
    path = (
        ["runtime", "gateway"]
        + (["approval"] if with_approval else [])
        + [
            "identity",
            "read-data",
        ]
    )
    data["connections"] = [
        {
            "id": f"{source}-to-{target}",
            "source": source,
            "target": target,
            "evidence": {"source": "diagram", "status": "observed"},
        }
        for source, target in pairwise(path)
    ]
    request = {
        "graph": data,
        "cloud": "aws",
        "access": [{"node_id": "read-data", "access": mode}] if mode else [],
    }
    response = TestClient(create_app()).post("/api/morph/agent-ready", json=request)
    assert response.status_code == (200 if valid else 422)
