from copy import deepcopy
from itertools import pairwise
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient

from archmorph.agent_ready import Access, MorphResult, assess, morph, summarize
from archmorph.app import create_app
from archmorph.compromise import analyze_compromise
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


def provider_of(result: MorphResult, part: str) -> str:
    """The ID of the node that provides something agents need, whether it is new or not."""
    found = [item.node_id for item in result.added if item.part == part]
    found += [item.node_id for item in result.covered if item.part == part]
    return found[0]


ADDED = {
    "aws": [
        "aws_bedrockagentcore_agent_runtime",
        "aws_iam_role",
        "aws_bedrockagentcore_gateway",
        "aws_bedrockagentcore_memory",
        "aws_cloudwatch_log_group",
        "archmorph_approval_step",
    ],
    "azure": [
        "azurerm_cognitive_account_project",
        "azurerm_cognitive_account",
        "archmorph_agent_identity",
        "azurerm_api_management",
        "azurerm_cosmosdb_account",
        "azurerm_application_insights",
        "archmorph_approval_step",
    ],
    "gcp": [
        "google_vertex_ai_reasoning_engine",
        "google_network_services_agent_gateway",
        "google_logging_project_bucket_config",
        "archmorph_approval_step",
    ],
}


@pytest.mark.parametrize("cloud", ["aws", "azure", "gcp"])
def test_morph_adds_products_and_controlled_paths(cloud: Any) -> None:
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
    # Every need is met, and by one part that is either new or named under "covered".
    met = [item.part for item in result.covered] + sorted({item.part for item in result.added})
    assert sorted(met) == sorted(before.missing)
    assert all(item.risk.startswith("ASI") and item.control for item in result.added)
    assert result.can_use == ["read-data", "write-data"]
    added = [node for node in result.graph.nodes if node.id not in {"read-data", "write-data"}]
    assert [node.kind for node in added] == ADDED[cloud]
    assert all(node.provider == cloud and node.evidence.status == "proposed" for node in added)
    runtime = provider_of(result, "archmorph_agent_runtime")
    gateway = provider_of(result, "archmorph_tool_gateway")
    approval = provider_of(result, "archmorph_approval_step")
    for target in ("read-data", "write-data"):
        assert reachable(result.graph, runtime, target)
        assert not reachable(result.graph, runtime, target, blocked=gateway)
        assert not any(
            edge.source == runtime and edge.target == target for edge in result.graph.connections
        )
    assert not reachable(result.graph, runtime, "write-data", blocked=approval)
    assert reachable(result.graph, runtime, "read-data", blocked=approval)
    assert all(edge.evidence.status == "proposed" for edge in result.graph.connections)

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
    assert len(body["graph"]["nodes"]) == 2 + len(body["added"]) == 9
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
    data["nodes"][0]["id"] = "aws_bedrockagentcore_agent_runtime"
    graph = Graph.model_validate(data)
    first = morph(graph, "aws", [])
    assert first.graph.nodes[2].id == "aws_bedrockagentcore_agent_runtime_2"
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
    assert provider_of(result, "archmorph_agent_identity") == "existing-identity"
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
    result = morph(Graph.model_validate(graph_data()), "aws", [])
    graph, gateway = result.graph, provider_of(result, "archmorph_tool_gateway")
    response = TestClient(create_app()).post(
        "/api/morph/agent-ready",
        json={
            "graph": graph.model_dump(),
            "cloud": "aws",
            "access": [{"node_id": gateway, "access": "read"}],
        },
    )
    assert response.status_code == 422


def test_changed_access_reconciles_generated_routes() -> None:
    graph = Graph.model_validate(graph_data())
    read = [Access(node_id="read-data", access="read")]
    write = [Access(node_id="read-data", access="write")]
    result = morph(graph, "aws", read)
    first = result.graph
    approval = provider_of(result, "archmorph_approval_step")
    runtime = provider_of(result, "archmorph_agent_runtime")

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
    assert routes[0].evidence.status == "proposed"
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
    result = morph(Graph.model_validate(graph_data()), "aws", [])
    graph, identity = result.graph, provider_of(result, "archmorph_agent_identity")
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


PRODUCTS = {
    "aws": (
        "aws_bedrockagentcore_agent_runtime",
        "aws_bedrockagentcore_gateway",
        "aws_s3_bucket",
        "aws_bedrock_guardrail",
    ),
    "azure": (
        "azurerm_cognitive_account_project",
        "azurerm_api_management",
        "azurerm_storage_account",
        "azurerm_cognitive_deployment",
    ),
    "gcp": (
        "google_vertex_ai_reasoning_engine",
        "google_network_services_agent_gateway",
        "google_storage_bucket",
        "google_model_armor_template",
    ),
}


def product_design(cloud: str, runtime_link: str = "sends_to") -> dict[str, Any]:
    runtime, gateway, files, model = PRODUCTS[cloud]
    kinds = {
        "runtime": runtime,
        "gateway": gateway,
        "files": files,
        "model": model,
        "read-data": files,
        "write-data": files,
    }
    links = [("runtime", "gateway", runtime_link), ("runtime", "files", "sends_to")]
    links.append(("gateway", "model", "sends_to"))
    return {
        "nodes": [
            {
                "id": node_id,
                "name": node_id,
                "kind": kind,
                "provider": cloud,
                "evidence": {"source": "design", "status": "stated"},
            }
            for node_id, kind in kinds.items()
        ],
        "connections": [
            {
                "id": f"{source}-to-{target}",
                "source": source,
                "target": target,
                "kind": kind,
                "evidence": {"source": "design", "status": "stated"},
            }
            for source, target, kind in links
        ],
    }


@pytest.mark.parametrize("cloud", ["aws", "azure", "gcp"])
def test_products_in_the_design_provide_the_runtime_and_tool_gateway(cloud: Any) -> None:
    graph = Graph.model_validate(product_design(cloud))
    access = [
        Access(node_id="read-data", access="read"),
        Access(node_id="write-data", access="write"),
    ]

    before = assess(graph, cloud)
    assert {"archmorph_agent_runtime", "archmorph_tool_gateway"} <= set(before.present)
    assert "archmorph_agent_runtime" not in before.missing
    assert "archmorph_tool_gateway" not in before.missing

    result = morph(graph, cloud, access)
    added = {item.part for item in result.added}
    assert added <= set(before.missing)
    assert "archmorph_agent_runtime" not in added
    assert "archmorph_tool_gateway" not in added
    assert all(edge in result.graph.connections for edge in graph.connections)
    assert not reachable(result.graph, "runtime", "read-data", blocked="gateway")
    assert not reachable(result.graph, "runtime", "write-data", blocked="gateway")
    approval = next(item.node_id for item in result.added if item.part == "archmorph_approval_step")
    assert not reachable(result.graph, "runtime", "write-data", blocked=approval)
    assert any(
        edge.source == "gateway" and edge.target == "read-data" for edge in result.graph.connections
    )
    assert assess(result.graph, cloud).missing == []
    assert morph(result.graph, cloud, access).graph == result.graph

    attack = {item.node_id: item for item in analyze_compromise(result.graph, "runtime").reachable}
    assert attack["read-data"].crosses_tool_gateway
    assert attack["write-data"].crosses_tool_gateway
    assert attack["write-data"].crosses_approval_step


@pytest.mark.parametrize("cloud", ["aws", "azure", "gcp"])
@pytest.mark.parametrize("source", ["runtime", "files", "model"])
def test_product_parts_cannot_bypass_controls_to_a_selected_node(cloud: Any, source: str) -> None:
    data = product_design(cloud)
    data["connections"].append(
        {
            "id": "bypass",
            "source": source,
            "target": "write-data",
            "evidence": {"source": "design", "status": "stated"},
        }
    )
    with pytest.raises(ValueError, match="bypass"):
        morph(Graph.model_validate(data), cloud, [Access(node_id="write-data", access="write")])


def test_products_count_only_in_their_own_cloud() -> None:
    data = product_design("aws")
    for node in data["nodes"]:
        node["provider"] = "azure"
    graph = Graph.model_validate(data)
    assert assess(graph, "azure").present == []
    assert [n.kind for n in morph(graph, "azure", []).graph.nodes[6:]] == ADDED["azure"]


def test_api_management_is_a_tool_gateway_only_when_an_agent_sends_requests_to_it() -> None:
    graph = Graph.model_validate(product_design("azure", runtime_link="needs"))
    assessment = assess(graph, "azure")
    assert "archmorph_agent_runtime" in assessment.present
    assert "archmorph_tool_gateway" in assessment.missing
    result = morph(graph, "azure", [])
    assert [item.part for item in result.added].count("archmorph_tool_gateway") == 1
    attack = {item.node_id: item for item in analyze_compromise(graph, "runtime").reachable}
    assert not attack["model"].crosses_tool_gateway


@pytest.mark.parametrize("cloud", ["aws", "azure", "gcp"])
def test_revoked_access_through_a_product_gateway_is_removed(cloud: Any) -> None:
    graph = Graph.model_validate(product_design(cloud))
    granted = morph(graph, cloud, [Access(node_id="read-data", access="read")]).graph
    assert reachable(granted, "gateway", "read-data")

    revoked = morph(granted, cloud, []).graph
    assert not reachable(revoked, "gateway", "read-data")
    assert all(edge in revoked.connections for edge in graph.connections)


def test_added_runtime_keeps_the_links_of_a_product_gateway() -> None:
    data = product_design("aws")
    data["nodes"] = [node for node in data["nodes"] if node["id"] != "runtime"]
    data["nodes"].append(
        {
            "id": "role",
            "name": "role",
            "kind": "aws_iam_role",
            "provider": "aws",
            "evidence": {"source": "design", "status": "stated"},
        }
    )
    data["connections"] = [
        {
            "id": "gateway-to-role",
            "source": "gateway",
            "target": "role",
            "evidence": {"source": "design", "status": "stated"},
        }
    ]
    graph = Graph.model_validate(data)
    access = [Access(node_id="write-data", access="write")]
    result = morph(graph, "aws", access)
    runtime = next(item.node_id for item in result.added if item.part == "archmorph_agent_runtime")
    assert graph.connections[0] in result.graph.connections
    assert reachable(result.graph, runtime, "role")

    data["connections"].append(
        {
            "id": "role-to-write-data",
            "source": "role",
            "target": "write-data",
            "evidence": {"source": "design", "status": "stated"},
        }
    )
    with pytest.raises(ValueError, match="bypass"):
        morph(Graph.model_validate(data), "aws", access)


def test_a_design_with_an_agent_platform_only_gets_what_is_missing() -> None:
    kinds = {
        "platform": "azurerm_cognitive_account",
        "agents": "azurerm_cognitive_account_project",
        "gateway": "azurerm_api_management",
        "identity": "archmorph_agent_identity",
        "history": "azurerm_cosmosdb_account",
        "traces": "azurerm_application_insights",
        "orders": "azurerm_mssql_database",
        "carts": "azurerm_cosmosdb_account",
    }
    evidence = {"source": "design", "status": "proposed"}
    data = {
        "nodes": [
            {"id": key, "name": key, "kind": kind, "provider": "azure", "evidence": evidence}
            | {"area": "Agents"}
            for key, kind in kinds.items()
        ],
        "connections": [
            {"id": f"to-{key}", "source": "agents", "target": key, "kind": "sends_to"}
            | {"evidence": evidence}
            for key in ("gateway", "identity", "history", "traces")
        ],
    }
    result = morph(Graph.model_validate(data), "azure", [])

    assert [item.part for item in result.added] == ["archmorph_approval_step"]
    assert result.graph.nodes[-1].area == "Agents"
    covered = {item.part: item.node_id for item in result.covered}
    assert covered == {
        "archmorph_agent_runtime": "agents",
        "archmorph_agent_identity": "identity",
        "archmorph_tool_gateway": "gateway",
        "archmorph_model_gateway": "gateway",
        "archmorph_code_execution": "agents",
        "archmorph_memory": "history",
        "archmorph_tracing_limits": "traces",
    }
    # A database that no agent uses is not the memory of the agents, and can be given to them.
    assert result.can_use == ["platform", "orders", "carts"]
    assert result.already_reached == []


def test_links_that_were_there_before_are_named_and_can_be_changed() -> None:
    data = product_design("aws")
    data["connections"].append(
        {"id": "old", "source": "gateway", "target": "write-data", "kind": "sends_to"}
        | {"evidence": {"source": "design", "status": "stated"}}
    )
    graph = Graph.model_validate(data)

    before = morph(graph, "aws", [])
    # Agents reach the files around the gateway, so access through it cannot be given.
    assert before.can_use == ["model", "read-data", "write-data"]
    assert before.already_reached == ["files", "model", "write-data"]
    assert "also let them reach: files, model, write-data." in summarize(before)

    after = morph(graph, "aws", [Access(node_id="write-data", access="write")])
    approval = provider_of(after, "archmorph_approval_step")
    assert not reachable(after.graph, "runtime", "write-data", blocked=approval)
    assert after.already_reached == ["files", "model"]
    assert after.stays_linked == ["files", "model", "write-data"]


def test_an_agent_never_gets_the_role_of_another_agent() -> None:
    evidence = {"source": "design", "status": "observed"}
    kinds = {key: "aws_bedrockagentcore_agent_runtime" for key in "abcd"}
    kinds |= {"role-a": "aws_iam_role", "role-b": "aws_iam_role"}
    data = {
        "nodes": [
            {"id": key, "name": key, "kind": kind, "provider": "aws", "evidence": evidence}
            for key, kind in kinds.items()
        ],
        "connections": [
            {"id": f"{key}-role", "source": key, "target": f"role-{key}", "evidence": evidence}
            for key in ("a", "b")
        ],
    }
    result = morph(Graph.model_validate(data), "aws", [])
    roles = {node.id for node in result.graph.nodes if node.kind == "aws_iam_role"}
    used = {
        key: [e.target for e in result.graph.connections if e.source == key and e.target in roles]
        for key in "abcd"
    }
    assert used == {
        "a": ["role-a"],
        "b": ["role-b"],
        "c": ["aws_iam_role"],
        "d": ["aws_iam_role_2"],
    }
    assert morph(result.graph, "aws", []).graph == result.graph


def test_an_agent_never_gets_the_memory_of_another_agent() -> None:
    data = product_design("azure")
    data["nodes"] += [
        data["nodes"][0] | {"id": "second"},
        data["nodes"][0] | {"id": "history", "kind": "azurerm_cosmosdb_account"},
    ]
    data["connections"].append(data["connections"][1] | {"id": "own", "target": "history"})
    result = morph(Graph.model_validate(data), "azure", [])
    stores = {n.id for n in result.graph.nodes if n.kind == "azurerm_cosmosdb_account"}
    used = [(e.source, e.target) for e in result.graph.connections if e.target in stores]
    assert used == [("runtime", "history"), ("second", "azurerm_cosmosdb_account")]
    assert morph(result.graph, "azure", []).graph == result.graph
    identities = [n.id for n in result.graph.nodes if n.kind == "archmorph_agent_identity"]
    users = [(e.source, e.target) for e in result.graph.connections if e.target in identities]
    assert users == [("runtime", identities[0]), ("second", identities[1])]


def test_what_one_runtime_does_for_itself_is_added_for_another() -> None:
    data = product_design("gcp")
    data["nodes"].append(data["nodes"][0] | {"id": "custom", "kind": "archmorph_agent_runtime"})
    # Asking another runtime for help does not give the own agents what that one has.
    data["connections"].append(data["connections"][0] | {"id": "a", "source": "custom"})
    data["connections"].append(
        data["connections"][0] | {"id": "b", "source": "custom", "target": "runtime"}
    )
    result = morph(Graph.model_validate(data), "gcp", [])
    kinds = {node.id: node.kind for node in result.graph.nodes}
    links = [(e.source, kinds[e.target]) for e in result.graph.connections]
    for kind in ("archmorph_agent_identity", "archmorph_code_execution", "archmorph_memory"):
        assert ("custom", kind) in links
        assert ("runtime", kind) not in links
    assert morph(result.graph, "gcp", []).graph == result.graph


def test_access_reaches_every_runtime_when_there_are_two_gateways() -> None:
    data = product_design("aws")
    data["nodes"] += [
        data["nodes"][0] | {"id": "second"},
        data["nodes"][1] | {"id": "second-gateway"},
    ]
    data["connections"].append(
        data["connections"][0] | {"id": "own", "source": "second", "target": "second-gateway"}
    )
    graph = Graph.model_validate(data)
    result = morph(graph, "aws", [Access(node_id="read-data", access="read")]).graph
    assert reachable(result, "runtime", "read-data") and reachable(result, "second", "read-data")
    assert not reachable(morph(graph, "aws", []).graph, "second", "gateway")


def test_parts_behind_a_chosen_part_are_named() -> None:
    data = graph_data()
    data["connections"] = [
        {"id": "behind", "source": "read-data", "target": "write-data", "kind": "sends_to"}
        | {"evidence": {"source": "diagram", "status": "observed"}}
    ]
    result = morph(Graph.model_validate(data), "aws", [Access(node_id="read-data", access="read")])
    assert result.already_reached == ["write-data"]


def test_agents_send_their_traces_to_the_place_that_is_there() -> None:
    data = graph_data()
    data["nodes"].append(
        data["nodes"][0] | {"id": "logs", "name": "Logs", "kind": "aws_cloudwatch_log_group"}
    )
    result = morph(Graph.model_validate(data), "aws", [])
    assert provider_of(result, "archmorph_tracing_limits") == "logs"
    assert "aws_cloudwatch_log_group" not in [n.kind for n in result.graph.nodes[3:]]
    assert morph(result.graph, "aws", []).graph == result.graph
