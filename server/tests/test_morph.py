from itertools import permutations
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from archmorph.app import create_app
from archmorph.capture import capture_terraform
from archmorph.catalog import Capability, Cloud, catalog
from archmorph.graph import Connection, Evidence, Graph, Node
from archmorph.morph import morph_cloud
from archmorph.ship import ship_graph


def node(node_id: str, kind: str, provider: str) -> Node:
    return Node.model_validate(
        {
            "id": node_id,
            "name": f"Name {node_id}",
            "kind": kind,
            "provider": provider,
            "region": "original-region",
            "zones": ["original-zone"],
            "evidence": {"source": "diagram", "status": "observed"},
        }
    )


@pytest.mark.parametrize(("source", "target"), list(permutations(get_args(Cloud), 2)))
def test_every_catalog_mapping(source: Cloud, target: Cloud) -> None:
    graph = Graph(
        nodes=[
            node(capability.name, capability.services[source].terraform_type, source)
            for capability in catalog.capabilities
        ]
    )
    before = graph.model_copy(deep=True)

    result = morph_cloud(graph, target)

    assert graph == before
    for original, converted, entry, capability in zip(
        graph.nodes, result.graph.nodes, result.report.entries, catalog.capabilities, strict=True
    ):
        comparison = next(
            item for item in capability.comparisons if set(item.clouds) == {source, target}
        )
        assert (converted.id, converted.name) == (original.id, original.name)
        assert converted.kind == capability.services[target].terraform_type
        assert converted.provider == target
        assert converted.region is None
        assert converted.zones == []
        assert converted.evidence.status == "inferred"
        assert original.id in converted.evidence.source
        assert capability.name in converted.evidence.source
        assert entry.node_id == original.id
        assert entry.original_kind == original.kind
        assert entry.new_kind == converted.kind
        assert entry.verdict == comparison.verdict
        assert entry.differences == comparison.differences
        assert entry.location_required
    assert sum(result.report.totals.values()) == len(graph.nodes)


@pytest.mark.parametrize(
    ("capability", "source", "kind"),
    [
        (capability, cloud, kind)
        for capability in catalog.capabilities
        for cloud, service in capability.services.items()
        for kind in service.other_types
    ],
)
def test_every_other_type_moves_and_stays_on_its_cloud(
    capability: Capability, source: Cloud, kind: str
) -> None:
    for provider in (source, "other"):
        graph = Graph(nodes=[node("alternate", kind, provider)])
        before = graph.model_copy(deep=True)
        same = morph_cloud(graph, source)
        assert same.graph == before
        assert same.report.entries[0].verdict == "unchanged"
        assert not same.report.entries[0].location_required
        for target in get_args(Cloud):
            if target == source:
                continue
            result = morph_cloud(graph, target)
            comparison = next(
                item for item in capability.comparisons if set(item.clouds) == {source, target}
            )
            assert result.graph.nodes[0].kind == capability.services[target].terraform_type
            assert result.graph.nodes[0].provider == target
            assert result.report.entries[0].verdict == comparison.verdict
            assert result.report.entries[0].differences == comparison.differences
            assert result.report.entries[0].location_required
        assert graph == before


def test_mixed_graph_preserves_unsupported_and_unchanged_nodes_and_connections() -> None:
    graph = Graph(
        nodes=[
            node("convert", "aws_instance", "aws"),
            node("unknown", "custom_service", "gcp"),
            node("target-unknown", "custom_service", "azure"),
            node("same", "azurerm_linux_virtual_machine", "azure"),
            node("gcp", "google_compute_instance", "gcp"),
        ],
        connections=[
            Connection(
                id="link",
                source="convert",
                target="unknown",
                evidence=Evidence(source="diagram", status="observed"),
            )
        ],
    )
    before = graph.model_copy(deep=True)
    result = morph_cloud(graph, "azure")

    assert graph == before
    assert result.graph.connections == graph.connections
    assert result.graph.nodes[1] == graph.nodes[1]
    assert result.graph.nodes[2] == graph.nodes[2]
    assert result.graph.nodes[3] == graph.nodes[3]
    assert [entry.node_id for entry in result.report.entries] == [
        "convert",
        "unknown",
        "target-unknown",
        "same",
        "gcp",
    ]
    assert result.report.entries[1].verdict == "unsupported"
    assert result.report.entries[2].verdict == "unchanged"
    assert result.report.entries[3].verdict == "unchanged"
    assert result.report.entries[1].differences == result.report.entries[2].differences == []
    assert not result.report.entries[1].location_required
    assert not result.report.entries[2].location_required
    assert result.graph.nodes[2].region == "original-region"
    assert result.graph.nodes[2].zones == ["original-zone"]
    assert result.graph.nodes[2].evidence == graph.nodes[2].evidence
    assert result.report.totals["unsupported"] == 1
    assert result.report.totals["unchanged"] == 2
    assert sum(result.report.totals.values()) == 5

    result.graph.nodes[1].zones.append("new-zone")
    result.graph.nodes[2].zones.append("new-zone")
    result.graph.connections[0].evidence.source = "changed"
    assert graph == before


@pytest.mark.parametrize("kind", ["aws_lb", "aws_alb"])
def test_ambiguous_aws_load_balancer_warns_about_the_http_target(kind: str) -> None:
    graph = Graph(nodes=[node("lb", kind, "aws")])

    entry = morph_cloud(graph, "azure").report.entries[0]

    assert entry.new_kind == "azurerm_lb"
    assert entry.verdict == "works_with_changes"
    for detail in ("HTTP/HTTPS at layer 7", "layer 4", "Azure Application Gateway", "provisional"):
        assert detail in entry.differences[0]


def test_explicit_load_balancer_evidence_selects_azure_target() -> None:
    graph = Graph(
        nodes=[
            node("http", "aws_lb", "aws"),
            node("tcp", "aws_alb", "aws"),
            node("appliance", "aws_lb", "aws"),
            node("unknown", "aws_lb", "aws"),
        ]
    )
    for part, subtype in zip(graph.nodes[:3], ("application", "network", "gateway"), strict=True):
        part.evidence.source = f"network.tf:2; Terraform load_balancer_type={subtype}"
    graph.nodes[3].evidence = Evidence(
        source="guess; Terraform load_balancer_type=application", status="inferred"
    )

    moved = morph_cloud(Graph.model_validate_json(graph.model_dump_json()), "azure")
    http, tcp, appliance, unknown = moved.report.entries
    assert http.new_kind == "azurerm_application_gateway"
    assert "layer 7" in http.differences[0]
    assert "provisional" not in http.differences[0]
    assert tcp.new_kind == "azurerm_lb"
    assert "inbound layer 4" in tcp.differences[0]
    assert appliance.verdict == "unsupported"
    assert moved.graph.nodes[2] == graph.nodes[2]
    assert unknown.new_kind == "azurerm_lb"
    assert "provisional" in unknown.differences[0]
    for entry in (http, tcp, unknown):
        assert "backend egress separately" in entry.differences[1]
    exported = ship_graph(moved.graph)
    assert 'resource "azurerm_application_gateway" "r_Name_http"' in exported.files["main.tf"]


@pytest.mark.parametrize("target", ["aws", "gcp"])
def test_azure_load_balancer_match_preserves_outbound_snat_decision(target: Cloud) -> None:
    graph = Graph(nodes=[node("lb", "azurerm_lb", "azure")])

    entry = morph_cloud(graph, target).report.entries[0]

    assert "inbound" in entry.differences[0]
    assert "outbound SNAT rules" in entry.differences[1]


@pytest.mark.parametrize("target", ["aws", "azure"])
def test_google_backend_cdn_match_is_conditional(target: Cloud) -> None:
    graph = Graph(nodes=[node("backend", "google_compute_backend_service", "gcp")])

    entry = morph_cloud(graph, target).report.entries[0]

    assert entry.verdict == "works_with_changes"
    assert "assumes Cloud CDN is enabled" in entry.differences[0]


@pytest.mark.parametrize("target", ["aws", "azure"])
def test_terraform_backend_with_cdn_disabled_is_not_moved_as_a_cdn(target: Cloud) -> None:
    graph = capture_terraform(
        {
            "main.tf": """
resource "google_compute_backend_service" "disabled" { enable_cdn = false }
resource "google_compute_backend_service" "enabled" { enable_cdn = true }
resource "google_compute_backend_service" "unknown" { enable_cdn = var.cache }
resource "google_compute_backend_service" "omitted" {}
resource "google_compute_backend_service" "null" { enable_cdn = null }
"""
        }
    )
    result = morph_cloud(graph, target)
    disabled, enabled, unknown, omitted, null = result.report.entries

    for index, entry in ((0, disabled), (3, omitted), (4, null)):
        assert entry.verdict == "unsupported"
        assert entry.new_kind == "google_compute_backend_service"
        assert not entry.location_required
        assert "Cloud CDN is disabled" in entry.differences[0]
        assert result.graph.nodes[index] == graph.nodes[index]
    assert graph.nodes[0].evidence.source.startswith("main.tf:2")
    for entry in (enabled, unknown):
        assert entry.verdict == "works_with_changes"
        assert entry.new_kind == (
            "azurerm_cdn_frontdoor_profile" if target == "azure" else "aws_cloudfront_distribution"
        )


def test_nat_match_accounts_for_regional_aws_gateways() -> None:
    graph = Graph(nodes=[node("egress", "aws_nat_gateway", "aws")])

    entry = morph_cloud(graph, "gcp").report.entries[0]

    assert "zonal and regional NAT gateways" in entry.differences[0]
    assert "does not support private NAT" in entry.differences[0]


def test_post_cloud_morph_and_validation() -> None:
    client = TestClient(create_app())
    graph = Graph(nodes=[node("vm", "aws_instance", "aws")]).model_dump(mode="json")
    response = client.post("/api/morph/cloud", json={"graph": graph, "target_cloud": "gcp"})

    assert response.status_code == 200
    assert response.json()["graph"]["nodes"][0]["kind"] == "google_compute_instance"
    assert response.json()["report"]["entries"][0]["location_required"] is True
    assert (
        client.post("/api/morph/cloud", json={"graph": graph, "target_cloud": "other"}).status_code
        == 422
    )
    assert (
        client.post(
            "/api/morph/cloud", json={"graph": graph, "target_cloud": "gcp", "extra": True}
        ).status_code
        == 422
    )


def test_empty_graph_has_zero_totals() -> None:
    result = morph_cloud(Graph(), "aws")

    assert result.graph == Graph()
    assert result.report.entries == []
    assert result.report.totals == {
        "unchanged": 0,
        "equivalent": 0,
        "works_with_changes": 0,
        "unsupported": 0,
    }


def test_mapping_uses_kind_when_provider_disagrees_and_does_not_mutate_catalog() -> None:
    graph = Graph(nodes=[node("vm", "aws_instance", "gcp")])
    capability = next(item for item in catalog.capabilities if item.name == "virtual_machine")
    before = capability.model_copy(deep=True)

    result = morph_cloud(graph, "azure")

    assert result.graph.nodes[0].kind == capability.services["azure"].terraform_type
    assert result.graph.nodes[0].provider == "azure"
    comparison = next(
        item for item in capability.comparisons if set(item.clouds) == {"aws", "azure"}
    )
    assert result.report.entries[0].differences == comparison.differences
    result.report.entries[0].differences.append("changed")
    assert capability == before
