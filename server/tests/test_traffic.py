import pytest
from fastapi.testclient import TestClient

from archmorph.app import create_app
from archmorph.graph import Connection, Evidence, Graph, Node
from archmorph.morph import morph_cloud
from archmorph.traffic import analyze_traffic

EVIDENCE = Evidence(source="test", status="observed")


def node(node_id: str, kind: str) -> Node:
    return Node(id=node_id, name=node_id, kind=kind, provider="aws", evidence=EVIDENCE)


def edge(source: str, target: str) -> Connection:
    return Connection(id=f"{source}->{target}", source=source, target=target, evidence=EVIDENCE)


@pytest.mark.parametrize(
    ("kind", "detail"),
    [
        ("aws_rds_cluster", "configured ACU bounds"),
        ("google_compute_backend_service", "does not identify origin scaling"),
    ],
)
def test_resource_type_alone_cannot_identify_scaling(kind: str, detail: str) -> None:
    graph = Graph(nodes=[node("entry", kind)])

    effect = analyze_traffic(graph, "entry", 10).affected[0]

    assert effect.scaling_mode == "unknown"
    assert effect.status == "unknown"
    assert detail in effect.note


def test_traffic_paths_modes_cycles_and_buffers() -> None:
    graph = Graph(
        nodes=[
            node("entry", "aws_lambda_function"),
            node("queue", "aws_sqs_queue"),
            node("a", "aws_ecs_service"),
            node("b", "aws_ecs_service"),
            node("database", "aws_db_instance"),
            node("network", "aws_vpc"),
            node("unknown", "unknown_resource"),
            node("unreachable", "aws_instance"),
        ],
        connections=[
            edge("entry", "queue"),
            edge("queue", "b"),
            edge("queue", "a"),
            edge("b", "database"),
            edge("a", "database"),
            edge("database", "entry"),
            edge("entry", "network"),
            edge("entry", "unknown"),
        ],
    )
    result = analyze_traffic(graph, "entry", 10)
    effects = {effect.node_id: effect for effect in result.affected}
    assert [effect.node_id for effect in result.affected] == [
        "database",
        "a",
        "b",
        "entry",
        "network",
        "queue",
        "unknown",
    ]
    assert effects["database"].path == ["entry", "queue", "a", "database"]
    assert (effects["database"].scaling_mode, effects["database"].status) == (
        "fixed",
        "likely_bottleneck",
    )
    assert (effects["a"].scaling_mode, effects["a"].status) == ("configured", "needs_configuration")
    assert (effects["entry"].scaling_mode, effects["entry"].status) == ("automatic", "check_limits")
    assert (effects["network"].scaling_mode, effects["network"].status) == (
        "not_applicable",
        "not_affected",
    )
    assert (effects["unknown"].scaling_mode, effects["unknown"].status) == ("unknown", "unknown")
    assert effects["database"].buffer_warning
    assert effects["queue"].buffer_warning
    assert effects["entry"].buffer_warning is None
    assert "unchanged" in result.assumption
    assert "caching, batching or queues" in result.assumption
    assert (
        analyze_traffic(
            Graph(nodes=list(reversed(graph.nodes)), connections=list(reversed(graph.connections))),
            "entry",
            10,
        )
        == result
    )


@pytest.mark.parametrize("kind", ["aws_sqs_queue", "aws_sns_topic", "aws_kinesis_stream"])
def test_buffer_warning_applies_to_each_buffer_kind(kind: str) -> None:
    graph = Graph(
        nodes=[node("buffer", kind), node("consumer", "aws_instance")],
        connections=[edge("buffer", "consumer")],
    )
    assert analyze_traffic(graph, "buffer", 2).affected[0].buffer_warning


def test_load_balancer_lists_direct_service_receiver() -> None:
    graph = Graph(
        nodes=[node("balancer", "aws_lb"), node("service", "aws_ecs_service")],
        connections=[edge("service", "balancer")],
    )

    result = analyze_traffic(graph, "balancer", 2)

    assert [effect.node_id for effect in result.affected] == ["balancer"]
    assert [receiver.model_dump() for receiver in result.affected[0].possible_receivers] == [
        {"node_id": "service", "depends_on": "balancer"}
    ]
    assert "run the test again starting at one of them" in result.assumption


def test_morphed_application_gateway_lists_direct_service_receiver() -> None:
    balancer = node("balancer", "aws_lb")
    balancer.evidence = Evidence(
        source="main.tf:1; Terraform load_balancer_type=application", status="observed"
    )
    graph = Graph(
        nodes=[balancer, node("service", "aws_ecs_service")],
        connections=[edge("service", "balancer")],
    )
    moved = morph_cloud(graph, "azure").graph

    assert moved.nodes[0].kind == "azurerm_application_gateway"
    result = analyze_traffic(moved, "balancer", 2)

    assert [effect.node_id for effect in result.affected] == ["balancer"]
    effect = result.affected[0]
    assert effect.scaling_mode == "unknown"
    assert "Application Gateway" in effect.note
    assert [receiver.model_dump() for receiver in effect.possible_receivers] == [
        {"node_id": "service", "depends_on": "balancer"}
    ]


def test_queue_lists_producer_and_consumer_without_following_them() -> None:
    graph = Graph(
        nodes=[
            node("queue", "aws_sqs_queue"),
            node("producer", "aws_ecs_service"),
            node("consumer", "aws_lambda_function"),
        ],
        connections=[edge("producer", "queue"), edge("consumer", "queue")],
    )

    result = analyze_traffic(graph, "queue", 2)

    assert [effect.node_id for effect in result.affected] == ["queue"]
    assert [receiver.model_dump() for receiver in result.affected[0].possible_receivers] == [
        {"node_id": "consumer", "depends_on": "queue"},
        {"node_id": "producer", "depends_on": "queue"},
    ]
    assert "cannot distinguish producers from consumers" in result.assumption


def test_api_validation_and_bounds() -> None:
    client = TestClient(create_app())
    graph = Graph(nodes=[node("entry", "aws_instance")]).model_dump()
    request = {"graph": graph, "node_id": "entry", "multiplier": 1000}
    response = client.post("/api/stress/traffic", json=request)
    assert response.status_code == 200
    assert response.json()["affected"][0]["path"] == ["entry"]
    for multiplier in [1, 0, -1, 1000.1]:
        response = client.post("/api/stress/traffic", json={**request, "multiplier": multiplier})
        assert response.status_code == 422
        assert "greater than 1 and at most 1000" in response.json()["detail"]
    for invalid_multiplier in ["2", True, None]:
        assert (
            client.post(
                "/api/stress/traffic", json={**request, "multiplier": invalid_multiplier}
            ).status_code
            == 422
        )
    response = client.post("/api/stress/traffic", json={**request, "node_id": "missing"})
    assert response.status_code == 422
    assert "node_id" in response.json()["detail"]
