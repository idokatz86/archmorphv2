from copy import deepcopy
from typing import Any

import pytest
from fastapi.testclient import TestClient

from archmorph.app import create_app
from archmorph.compare import compare_graphs
from archmorph.graph import Connection, Graph, Node


def graph_data() -> dict[str, Any]:
    return {
        "nodes": [
            {
                "id": "web",
                "name": "Web",
                "kind": "aws_instance",
                "provider": "aws",
                "region": "us-east-1",
                "evidence": {"source": "diagram:1", "status": "observed"},
            },
            {
                "id": "database",
                "name": "Database",
                "kind": "aws_db_instance",
                "provider": "aws",
                "region": None,
                "evidence": {"source": "diagram:2", "status": "inferred"},
            },
            {
                "id": "worker",
                "name": "Worker",
                "kind": "aws_instance",
                "provider": "aws",
                "region": "us-east-1",
                "evidence": {"source": "diagram:3", "status": "observed"},
            },
        ],
        "connections": [
            {
                "id": "web-db",
                "source": "web",
                "target": "database",
                "evidence": {"source": "diagram:4", "status": "observed"},
            }
        ],
    }


def graph(data: dict[str, Any]) -> Graph:
    return Graph.model_validate(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", "Frontend"),
        ("kind", "aws_lambda_function"),
        ("provider", "azure"),
        ("region", "westus"),
    ],
)
def test_node_changes_report_old_and_new_values(field: str, value: str) -> None:
    before_data = graph_data()
    after_data = deepcopy(before_data)
    after_data["nodes"][0][field] = value

    result = compare_graphs(graph(before_data), graph(after_data))

    assert len(result.nodes.changed) == 1
    assert result.nodes.changed[0].fields[field].before == before_data["nodes"][0][field]
    assert result.nodes.changed[0].fields[field].after == value
    assert result.nodes.unchanged == 2


@pytest.mark.parametrize("field", ["source", "target"])
def test_connection_changes_report_old_and_new_values(field: str) -> None:
    before_data = graph_data()
    after_data = deepcopy(before_data)
    after_data["connections"][0][field] = "worker"

    result = compare_graphs(graph(before_data), graph(after_data))

    assert len(result.connections.changed) == 1
    assert (
        result.connections.changed[0].fields[field].before == before_data["connections"][0][field]
    )
    assert result.connections.changed[0].fields[field].after == "worker"


def test_all_model_fields_except_id_and_evidence_are_compared() -> None:
    before = graph(graph_data())
    excluded = {"id", "evidence", "settings"}  # settings have their own rules

    for model, collection_name, item_id in (
        (Node, "nodes", "web"),
        (Connection, "connections", "web-db"),
    ):
        for field in model.model_fields:
            if field in excluded:
                continue

            old_item = next(item for item in getattr(before, collection_name) if item.id == item_id)
            changed_value: Any = [{"changed_field": field}]
            while changed_value == getattr(old_item, field):
                changed_value.append("changed")
            new_item = old_item.model_copy(update={field: changed_value})
            new_collection = [
                new_item if item.id == item_id else item
                for item in getattr(before, collection_name)
            ]
            after = before.model_copy(update={collection_name: new_collection})

            result = compare_graphs(before, after)

            changes = (
                result.nodes.changed if collection_name == "nodes" else result.connections.changed
            )
            assert len(changes) == 1
            assert set(changes[0].fields) == {field}
            assert changes[0].fields[field].before == getattr(old_item, field)
            assert changes[0].fields[field].after == changed_value


def test_added_and_removed_items_are_sorted_by_id() -> None:
    before_data = graph_data()
    after_data = deepcopy(before_data)
    before_data["nodes"] = [node for node in before_data["nodes"] if node["id"] != "web"]
    before_data["connections"] = []
    after_data["nodes"].extend(
        [
            {
                **after_data["nodes"][0],
                "id": "z-added",
            },
            {
                **after_data["nodes"][0],
                "id": "a-added",
            },
        ]
    )
    after_data["connections"].extend(
        [
            {
                "id": "z-link",
                "source": "web",
                "target": "database",
                "evidence": {"source": "test", "status": "observed"},
            },
            {
                "id": "a-link",
                "source": "worker",
                "target": "database",
                "evidence": {"source": "test", "status": "observed"},
            },
        ]
    )

    result = compare_graphs(graph(before_data), graph(after_data))

    assert [node.id for node in result.nodes.added] == ["a-added", "web", "z-added"]
    assert [node.id for node in result.nodes.removed] == []
    assert [connection.id for connection in result.connections.added] == [
        "a-link",
        "web-db",
        "z-link",
    ]
    assert [connection.id for connection in result.connections.removed] == []


def test_removed_items_are_reported() -> None:
    before_data = graph_data()
    after_data = deepcopy(before_data)
    after_data["nodes"] = [node for node in after_data["nodes"] if node["id"] != "worker"]
    after_data["connections"] = []

    result = compare_graphs(graph(before_data), graph(after_data))

    assert [node.id for node in result.nodes.removed] == ["worker"]
    assert [connection.id for connection in result.connections.removed] == ["web-db"]


def test_evidence_changes_are_separate_and_architecture_unchanged() -> None:
    before_data = graph_data()
    after_data = deepcopy(before_data)
    after_data["nodes"][0]["evidence"] = {"source": "notes:1", "status": "stated"}
    after_data["connections"][0]["evidence"] = {"source": "notes:2", "status": "inferred"}

    result = compare_graphs(graph(before_data), graph(after_data))

    assert result.nodes.changed == []
    assert result.nodes.unchanged == 3
    assert result.connections.changed == []
    assert result.connections.unchanged == 1
    assert [(change.item_type, change.id) for change in result.evidence_changes] == [
        ("connection", "web-db"),
        ("node", "web"),
    ]
    assert result.evidence_changes[0].before.source == "diagram:4"
    assert result.evidence_changes[0].after.source == "notes:2"


def test_equal_graphs_have_empty_diffs() -> None:
    data = graph_data()

    result = compare_graphs(graph(data), graph(deepcopy(data)))

    assert result.nodes.added == []
    assert result.nodes.removed == []
    assert result.nodes.changed == []
    assert result.nodes.unchanged == 3
    assert result.connections.added == []
    assert result.connections.removed == []
    assert result.connections.changed == []
    assert result.connections.unchanged == 1
    assert result.evidence_changes == []


def test_swapping_graphs_swaps_additions_and_removals() -> None:
    before_data = graph_data()
    after_data = deepcopy(before_data)
    after_data["nodes"] = [node for node in after_data["nodes"] if node["id"] != "worker"]
    after_data["nodes"].append(
        {
            **after_data["nodes"][0],
            "id": "cache",
        }
    )

    forward = compare_graphs(graph(before_data), graph(after_data))
    reverse = compare_graphs(graph(after_data), graph(before_data))

    assert [node.id for node in forward.nodes.added] == [node.id for node in reverse.nodes.removed]
    assert [node.id for node in forward.nodes.removed] == [node.id for node in reverse.nodes.added]
    assert forward.nodes.changed == reverse.nodes.changed == []


def test_post_compare_endpoint() -> None:
    data = graph_data()
    response = TestClient(create_app()).post(
        "/api/compare", json={"before": data, "after": deepcopy(data)}
    )

    assert response.status_code == 200
    assert response.json()["nodes"]["unchanged"] == 3
    assert response.json()["connections"]["unchanged"] == 1
    assert response.json()["evidence_changes"] == []


def test_post_compare_endpoint_rejects_unknown_fields() -> None:
    data = graph_data()
    response = TestClient(create_app()).post(
        "/api/compare",
        json={"before": data, "after": deepcopy(data), "unexpected": True},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("provider", "before", "after"),
    [("azure", "West Europe", "westeurope"), ("gcp", "europe-west4", "EUROPE-WEST4")],
)
def test_same_location_written_differently_is_unchanged(
    provider: str, before: str, after: str
) -> None:
    before_data = graph_data()
    before_data["nodes"][0].update(provider=provider, region=before)
    after_data = deepcopy(before_data)
    after_data["nodes"][0]["region"] = after

    result = compare_graphs(graph(before_data), graph(after_data))

    assert result.nodes.changed == []
    assert result.nodes.unchanged == 3


def test_similar_locations_are_changed_and_keep_written_text() -> None:
    before_data = graph_data()
    before_data["nodes"][0].update(provider="azure", region="West US")
    after_data = deepcopy(before_data)
    after_data["nodes"][0]["region"] = "West US 2"

    result = compare_graphs(graph(before_data), graph(after_data))

    assert result.nodes.changed[0].fields["region"].before == "West US"
    assert result.nodes.changed[0].fields["region"].after == "West US 2"


def test_same_zones_written_differently_are_unchanged() -> None:
    before_data = graph_data()
    before_data["nodes"][0].update(provider="azure", region="West Europe", zones=["Zone 1"])
    after_data = deepcopy(before_data)
    after_data["nodes"][0]["zones"] = ["zone1"]

    result = compare_graphs(graph(before_data), graph(after_data))

    assert result.nodes.changed == []
    assert result.nodes.unchanged == 3


def test_different_zones_are_changed_and_keep_written_text() -> None:
    before_data = graph_data()
    before_data["nodes"][0]["zones"] = ["us-east-1a"]
    after_data = deepcopy(before_data)
    after_data["nodes"][0]["zones"] = ["US-EAST-1B"]

    result = compare_graphs(graph(before_data), graph(after_data))

    assert result.nodes.changed[0].fields["zones"].before == ["us-east-1a"]
    assert result.nodes.changed[0].fields["zones"].after == ["US-EAST-1B"]


def test_changed_link_kind_is_reported() -> None:
    after_data = graph_data()
    after_data["connections"][0] |= {"kind": "sends_to", "kind_status": "stated"}
    response = TestClient(create_app()).post(
        "/api/compare", json={"before": graph_data(), "after": after_data}
    )

    assert response.status_code == 200
    assert response.json()["connections"]["changed"] == [
        {
            "id": "web-db",
            "fields": {
                "kind": {"before": "needs", "after": "sends_to"},
                "kind_status": {"before": "inferred", "after": "stated"},
            },
        }
    ]
