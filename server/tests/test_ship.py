from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hcl2.api import loads

import archmorph.ship as ship_module
from archmorph.app import create_app
from archmorph.catalog import Cloud, catalog
from archmorph.graph import Graph
from archmorph.morph import morph_cloud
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
    main = loads(result.files["main.tf"])
    versions = loads(result.files["versions.tf"])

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


@pytest.mark.parametrize(
    ("cloud", "kind"),
    [
        (cloud, kind)
        for capability in catalog.capabilities
        for cloud, service in capability.services.items()
        for kind in service.other_types
    ],
)
def test_exports_every_other_type(cloud: Cloud, kind: str) -> None:
    graph = Graph.model_validate({"nodes": [node("alternate", "Alternate", kind, "other")]})
    result = ship_graph(graph)
    resources = loads(result.files["main.tf"])["resource"]
    providers = loads(result.files["versions.tf"])["terraform"][0]["required_providers"][0]

    assert [next(iter(resource)) for resource in resources] == [kind]
    assert list(providers) == [ship_module.PROVIDERS[cloud][0]]
    assert "reconcile provider" in result.files["decision.md"]
    assert "## Unsupported nodes\n\n- None." in result.files["decision.md"]


@pytest.mark.parametrize(
    ("target", "databases"),
    [
        ("azure", [("aws", "aws_db_instance"), ("gcp", "google_sql_database_instance")]),
        ("gcp", [("aws", "aws_rds_cluster"), ("azure", "azurerm_postgresql_flexible_server")]),
        ("aws", [("gcp", "google_sql_database_instance")]),
    ],
)
def test_exports_each_moved_database_engine_assumption(
    target: Cloud, databases: list[tuple[Cloud, str]]
) -> None:
    graph = Graph.model_validate(
        {
            "nodes": [
                node(f"db-{i}", "Database", kind, provider)
                for i, (provider, kind) in enumerate(databases)
            ]
        }
    )
    moved = morph_cloud(graph, target)
    # Ship receives the graph alone, not the morph report.
    exported = ship_graph(Graph.model_validate_json(moved.graph.model_dump_json()))
    decision = exported.files["decision.md"]
    for entry in moved.report.entries:
        assert "assumes PostgreSQL" in entry.differences[0]
        line = next(line for line in decision.splitlines() if f"ID: {entry.node_id};" in line)
        assert f"First difference: {ship_module._markdown(entry.differences[0])}" in line


@pytest.mark.parametrize(
    ("kind", "cloud", "target", "caveat"),
    [
        ("aws_db_instance", "aws", "azure", "assumes PostgreSQL"),
        ("google_sql_database_instance", "gcp", "aws", "assumes PostgreSQL"),
        ("google_compute_backend_service", "gcp", "azure", "assumes Cloud CDN is enabled"),
        ("aws_cloudfront_distribution", "aws", "gcp", "assumes Cloud CDN is enabled"),
    ],
)
def test_exports_caveats_from_current_and_legacy_morph_evidence(
    kind: str, cloud: Cloud, target: Cloud, caveat: str
) -> None:
    graph = Graph.model_validate({"nodes": [node("move", "Move", kind, cloud)]})
    moved = morph_cloud(graph, target)
    entry = moved.report.entries[0]
    assert caveat in entry.differences[0]

    expected = f"First difference: {ship_module._markdown(entry.differences[0])}"
    decision = ship_graph(moved.graph).files["decision.md"]
    assert decision.count(expected) == 1

    evidence = moved.graph.nodes[0].evidence
    evidence.source = evidence.source.removeprefix(f"First difference: {entry.differences[0]} ")
    assert evidence.source.startswith("Node ")
    assert ship_graph(moved.graph).files["decision.md"].count(expected) == 1


@pytest.mark.parametrize(("first", "second"), [("aws", "azure"), ("azure", "aws")])
def test_exports_cdn_caveat_after_consecutive_moves(first: Cloud, second: Cloud) -> None:
    graph = Graph.model_validate(
        {
            "nodes": [
                node("backend", "Backend", "google_compute_backend_service", "gcp"),
                node("native", "Native CDN", "aws_cloudfront_distribution", "aws"),
            ]
        }
    )
    moved = morph_cloud(morph_cloud(graph, first).graph, second)
    backend, native = moved.report.entries
    assert "earlier match assumes Cloud CDN is enabled" in backend.differences[0]
    assert not any("Cloud CDN" in difference for difference in native.differences)
    assert len(backend.differences) == 2

    moved = morph_cloud(moved.graph, first)
    assert moved.report.entries[0].differences[0] == backend.differences[0]
    decision = ship_graph(Graph.model_validate_json(moved.graph.model_dump_json()))
    assert (
        decision.files["decision.md"].count(
            f"First difference: {ship_module._markdown(backend.differences[0])}"
        )
        == 1
    )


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
    assert len(loads(result.files["main.tf"])["resource"]) == 1
    providers = loads(result.files["versions.tf"])["terraform"][0]["required_providers"][0]
    assert list(providers) == ["aws"]
    assert r"not\_a\_resource" in result.files["decision.md"]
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
    resources = loads(forward.files["main.tf"])["resource"]
    names = [next(iter(resource["aws_instance"])) for resource in resources]
    assert len(set(names)) == len(nodes)
    assert all(name.isascii() and name.isidentifier() for name in names)


def test_names_preserve_suffix_collisions_across_bases() -> None:
    names = ["x_2", "x", "x", "x", "x_2", "x", "x_3"]
    graph = Graph.model_validate(
        {"nodes": [node(str(i), name, "aws_instance", "aws") for i, name in enumerate(names)]}
    )
    resources = loads(ship_graph(graph).files["main.tf"])["resource"]
    assert [next(iter(resource["aws_instance"])) for resource in resources] == [
        "r_x_2",
        "r_x",
        "r_x_3",
        "r_x_4",
        "r_x_2_2",
        "r_x_5",
        "r_x_3_2",
    ]


def test_duplicate_names_do_not_restart_suffix_search(monkeypatch: pytest.MonkeyPatch) -> None:
    class CountingSet(set[str]):
        checks = 0

        def __contains__(self, value: object) -> bool:
            type(self).checks += 1
            return super().__contains__(value)

    monkeypatch.setattr(ship_module, "set", CountingSet, raising=False)
    graph = Graph.model_validate(
        {"nodes": [node(f"{i:04}", "Web", "aws_instance", "aws") for i in range(200)]}
    )
    resources = loads(ship_graph(graph).files["main.tf"])["resource"]
    names = [next(iter(resource["aws_instance"])) for resource in resources]
    assert names == ["r_Web", *(f"r_Web_{i}" for i in range(2, 201))]
    assert CountingSet.checks <= 3 * len(names)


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
    assert len(loads(main)["resource"]) == 1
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
    loads(body["files"]["main.tf"])
    loads(body["files"]["versions.tf"])
    assert client.post("/api/ship", json={"graph": {}, "unexpected": True}).status_code == 422
    assert client.post("/api/ship", json={"graph": {"connections": [{}]}}).status_code == 422
