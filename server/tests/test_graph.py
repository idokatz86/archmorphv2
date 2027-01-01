from typing import Any

import pytest
from pydantic import ValidationError

from archmorph.graph import Graph


def graph_data() -> dict[str, Any]:
    return {
        "nodes": [
            {
                "id": "web",
                "name": "Web",
                "kind": "service",
                "provider": "aws",
                "region": "us-east-1",
                "evidence": {"source": "diagram:1", "status": "observed"},
            },
            {
                "id": "database",
                "name": "Database",
                "kind": "database",
                "provider": "azure",
                "evidence": {"source": "notes:1", "status": "stated"},
            },
        ],
        "connections": [
            {
                "id": "web-to-database",
                "source": "web",
                "target": "database",
                "evidence": {"source": "diagram:2", "status": "inferred"},
            }
        ],
    }


def test_json_round_trip() -> None:
    graph = Graph.model_validate(graph_data())

    assert graph.nodes[0].zones == []
    assert Graph.model_validate_json(graph.model_dump_json()) == graph


@pytest.mark.parametrize("zones", [[""], [" \t\n"], ["zone-a", ""], ["zone-a", "  "]])
def test_blank_zones_are_rejected(zones: list[str]) -> None:
    data = graph_data()
    data["nodes"][0]["zones"] = zones

    with pytest.raises(ValidationError, match="zone"):
        Graph.model_validate(data)


@pytest.mark.parametrize("provider", ["aws", "azure", "gcp", "other"])
def test_supported_providers(provider: str) -> None:
    data = graph_data()
    data["nodes"][0]["provider"] = provider

    assert Graph.model_validate(data).nodes[0].provider == provider


@pytest.mark.parametrize("duplicate", ["node", "connection", "across_types"])
def test_duplicate_ids_are_rejected(duplicate: str) -> None:
    data = graph_data()
    if duplicate == "node":
        data["nodes"].append(data["nodes"][0].copy())
    elif duplicate == "connection":
        data["connections"].append(data["connections"][0].copy())
    else:
        data["connections"][0]["id"] = data["nodes"][0]["id"]

    with pytest.raises(ValidationError, match="duplicate ID"):
        Graph.model_validate(data)


@pytest.mark.parametrize("endpoint", ["source", "target"])
def test_connection_to_missing_node_is_rejected(endpoint: str) -> None:
    data = graph_data()
    data["connections"][0][endpoint] = "missing"

    with pytest.raises(ValidationError, match="missing node"):
        Graph.model_validate(data)


@pytest.mark.parametrize("item", ["nodes", "connections"])
def test_evidence_is_required(item: str) -> None:
    data = graph_data()
    del data[item][0]["evidence"]

    with pytest.raises(ValidationError, match="evidence"):
        Graph.model_validate(data)


@pytest.mark.parametrize("field", ["source", "status"])
def test_evidence_fields_are_required(field: str) -> None:
    data = graph_data()
    del data["nodes"][0]["evidence"][field]

    with pytest.raises(ValidationError, match=field):
        Graph.model_validate(data)


@pytest.mark.parametrize("source", ["", "   "])
def test_evidence_source_must_identify_a_source(source: str) -> None:
    data = graph_data()
    data["nodes"][0]["evidence"]["source"] = source

    with pytest.raises(ValidationError, match="source"):
        Graph.model_validate(data)


@pytest.mark.parametrize("item", ["graph", "node", "connection", "evidence"])
def test_unknown_fields_are_rejected(item: str) -> None:
    data = graph_data()
    locations = {
        "graph": data,
        "node": data["nodes"][0],
        "connection": data["connections"][0],
        "evidence": data["nodes"][0]["evidence"],
    }
    locations[item]["unexpected"] = True

    with pytest.raises(ValidationError, match="unexpected"):
        Graph.model_validate(data)


def test_unknown_provider_and_evidence_status_are_rejected() -> None:
    data = graph_data()
    data["nodes"][0]["provider"] = "unknown"
    data["connections"][0]["evidence"]["status"] = "guessed"

    with pytest.raises(ValidationError) as exc:
        Graph.model_validate(data)

    assert "provider" in str(exc.value)
    assert "status" in str(exc.value)


def test_link_without_kind_means_needs_and_is_inferred() -> None:
    connection = Graph.model_validate(graph_data()).connections[0]

    assert (connection.kind, connection.kind_status) == ("needs", "inferred")


def test_link_kind_and_its_status_are_checked() -> None:
    data = graph_data()
    data["connections"][0] |= {"kind": "sends_to", "kind_status": "stated"}
    connection = Graph.model_validate(data).connections[0]
    assert (connection.kind, connection.kind_status) == ("sends_to", "stated")

    data["connections"][0] |= {"kind": "calls", "kind_status": "guessed"}
    with pytest.raises(ValidationError) as exc:
        Graph.model_validate(data)
    assert "kind" in str(exc.value)
    assert "kind_status" in str(exc.value)


def test_only_clear_types_get_a_guessed_mark() -> None:
    from archmorph.capture import capture_terraform

    graph = capture_terraform(
        {
            "main.tf": 'resource "aws_sesv2_email_identity" "mail" {}\n'
            'resource "azurerm_key_vault" "vault" {}\n'
            'resource "aws_s3_bucket" "files" {}\n'
        }
    )
    found = {node.id: [(m.name, m.evidence.status) for m in node.marks] for node in graph.nodes}
    assert found == {
        "aws_sesv2_email_identity.mail": [("way_out", "inferred")],
        "azurerm_key_vault.vault": [("sensitive", "inferred")],
        # No mark never means "not sensitive".
        "aws_s3_bucket.files": [],
    }
