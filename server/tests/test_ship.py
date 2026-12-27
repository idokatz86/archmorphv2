from datetime import date
from typing import Any

import hcl2
import pytest
from fastapi.testclient import TestClient

from archmorph.app import create_app
from archmorph.graph import Graph
from archmorph.ship import ship_graph


def node(id: str, name: str, kind: str, provider: str) -> dict[str, Any]:
    return {
        "id": id,
        "name": name,
        "kind": kind,
        "provider": provider,
        "region": "region-1",
        "zones": ["zone-1"],
        "evidence": {"source": "diagram:1", "status": "observed"},
    }


def test_exports_each_cloud_and_connections() -> None:
    data = {
        "nodes": [
            node("aws", "Web", "aws_instance", "aws"),
            node("azure", "Web", "azurerm_linux_virtual_machine", "azure"),
            node("gcp", "Web", "google_compute_instance", "gcp"),
        ],
        "connections": [
            {
                "id": "link",
                "source": "aws",
                "target": "azure",
                "evidence": {"source": "notes", "status": "stated"},
            }
        ],
    }
    result = ship_graph(Graph.model_validate(data))
    main = hcl2.loads(result.files["main.tf"])
    versions = hcl2.loads(result.files["versions.tf"])

    assert [next(iter(resource)) for resource in main["resource"]] == [
        "aws_instance",
        "azurerm_linux_virtual_machine",
        "google_compute_instance",
    ]
    names = [next(iter(next(iter(resource.values())))) for resource in main["resource"]]
    assert len(set(names)) == 3
    assert "depends on" in result.files["main.tf"]
    assert '"aws"' in result.files["main.tf"] and '"azure"' in result.files["main.tf"]
    assert result.files["main.tf"].count("TODO") >= 3
    terraform = versions["terraform"][0]
    assert terraform["required_version"] == ">= 1.0, < 2.0"
    providers = terraform["required_providers"][0]
    assert providers == {
        "aws": {"source": "hashicorp/aws", "version": "~> 6.0"},
        "azurerm": {"source": "hashicorp/azurerm", "version": "~> 5.0"},
        "google": {"source": "hashicorp/google", "version": "~> 8.0"},
    }
    decision = result.files["decision.md"]
    for text in ("region-1", "zone-1", "diagram:1", "observed", "notes", "stated"):
        assert text in decision
    assert str(date.today()) in decision
    assert result.validated is False
    assert "starting point" in result.message and "not been checked by Terraform" in result.message


def test_unsupported_nodes_and_only_used_providers() -> None:
    graph = Graph.model_validate(
        {
            "nodes": [
                node("a", "Known", "aws_instance", "other"),
                node("b", "Unknown", "not_a_resource", "gcp"),
            ],
            "connections": [
                {
                    "id": "edge",
                    "source": "b",
                    "target": "a",
                    "evidence": {"source": "user", "status": "inferred"},
                }
            ],
        }
    )
    result = ship_graph(graph)
    assert len(hcl2.loads(result.files["main.tf"])["resource"]) == 1
    providers = hcl2.loads(result.files["versions.tf"])["terraform"][0]["required_providers"][0]
    assert list(providers) == ["aws"]
    assert "not_a_resource" in result.files["decision.md"]
    assert "Unsupported" in result.files["decision.md"]
    assert '"b" depends on "a"' in result.files["main.tf"]
    assert "other" in result.files["decision.md"]
    assert "TODO" in result.files["decision.md"]


def test_names_are_valid_unique_and_order_independent() -> None:
    nodes = [
        node("1", "123", "aws_instance", "aws"),
        node("2", "!!!", "aws_instance", "aws"),
        node("3", "x", "aws_instance", "aws"),
        node("4", "x", "aws_instance", "aws"),
        node("5", "x_2", "aws_instance", "aws"),
        node("6", "☃", "aws_instance", "aws"),
    ]
    forward = ship_graph(Graph.model_validate({"nodes": nodes}))
    reverse = ship_graph(Graph.model_validate({"nodes": nodes[::-1]}))
    assert forward == reverse
    resources = hcl2.loads(forward.files["main.tf"])["resource"]
    names = [next(iter(resource["aws_instance"])) for resource in resources]
    assert len(set(names)) == len(nodes)
    assert all(name.isascii() and name.isidentifier() for name in names)


def test_hostile_text_cannot_escape_comments_or_markdown() -> None:
    hostile = 'evil\nresource "aws_instance" "injected" {}\r<script>alert(1)</script>'
    data = {
        "nodes": [
            {
                **node(hostile, hostile, "aws_instance", "aws"),
                "region": hostile,
                "zones": [hostile],
                "evidence": {"source": hostile, "status": "inferred"},
            },
            node("other", "Other", hostile, "other"),
        ],
        "connections": [
            {
                "id": hostile + "edge",
                "source": hostile,
                "target": "other",
                "evidence": {"source": hostile, "status": "stated"},
            }
        ],
    }
    result = ship_graph(Graph.model_validate(data))
    main = result.files["main.tf"]
    assert len(hcl2.loads(main)["resource"]) == 1
    assert "<script>" not in result.files["decision.md"]
    assert '\nresource "aws_instance" "injected"' not in main
    assert '\nresource "aws_instance" "injected"' not in result.files["decision.md"]


def test_empty_graph_and_api_validation() -> None:
    client = TestClient(create_app())
    response = client.post("/api/ship", json={"graph": {}})
    assert response.status_code == 200
    body = response.json()
    assert body["validated"] is False
    assert set(body["files"]) == {"main.tf", "versions.tf", "decision.md"}
    hcl2.loads(body["files"]["main.tf"])
    hcl2.loads(body["files"]["versions.tf"])
    assert client.post("/api/ship", json={"graph": {}, "unexpected": True}).status_code == 422
    assert client.post("/api/ship", json={"graph": {"connections": [{}]}}).status_code == 422
