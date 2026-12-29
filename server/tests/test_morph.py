from itertools import permutations
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from archmorph.app import create_app
from archmorph.capture import capture_terraform
from archmorph.catalog import Capability, Cloud, catalog
from archmorph.graph import Connection, Evidence, Graph, Node
from archmorph.morph import morph_cloud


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
        engine_not_named = original.kind in ("aws_db_instance", "google_sql_database_instance")
        unknown = [catalog.databases.unknown_engine] if engine_not_named else []
        assert entry.differences == unknown + comparison.differences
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
            unknown = [catalog.databases.unknown_engine] if kind == "aws_rds_cluster" else []
            assert result.report.entries[0].differences == unknown + comparison.differences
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
                kind="sends_to",
                kind_status="stated",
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


def database(engine: str, kind: str = "aws_db_instance", **extra: str) -> Graph:
    settings = {"engine": engine, **extra} if engine else extra
    lines = "".join(f'  {name} = "{value}"\n' for name, value in settings.items())
    return capture_terraform({"main.tf": f'resource "{kind}" "db" {{\n{lines}}}\n'})


GCP_MYSQL = {"database_version": "MYSQL_8_0"}
GCP_POSTGRES = {"database_version": "POSTGRES_16"}


@pytest.mark.parametrize(
    ("graph", "target", "kind", "engine"),
    [
        (database("mysql"), "azure", "azurerm_mysql_flexible_server", None),
        (database("mysql"), "gcp", "google_sql_database_instance", "mysql"),
        (
            database("aurora-mysql", "aws_rds_cluster"),
            "gcp",
            "google_sql_database_instance",
            "mysql",
        ),
        (database("postgres"), "azure", "azurerm_postgresql_flexible_server", None),
        (database("postgres"), "gcp", "google_sql_database_instance", "postgres"),
        (
            database("aurora-postgresql", "aws_rds_cluster"),
            "azure",
            "azurerm_postgresql_flexible_server",
            None,
        ),
        (
            database("", "google_sql_database_instance", **GCP_MYSQL),
            "azure",
            "azurerm_mysql_flexible_server",
            None,
        ),
        (
            database("", "google_sql_database_instance", **GCP_MYSQL),
            "aws",
            "aws_db_instance",
            "mysql",
        ),
        (
            database("", "google_sql_database_instance", **GCP_POSTGRES),
            "aws",
            "aws_db_instance",
            "postgres",
        ),
        (database("", "azurerm_mysql_flexible_server"), "aws", "aws_db_instance", "mysql"),
        (
            database("", "azurerm_mysql_flexible_server"),
            "gcp",
            "google_sql_database_instance",
            "mysql",
        ),
        (
            database("", "azurerm_postgresql_flexible_server"),
            "gcp",
            "google_sql_database_instance",
            "postgres",
        ),
    ],
)
def test_a_database_keeps_its_engine(
    graph: Graph, target: Cloud, kind: str, engine: str | None
) -> None:
    result = morph_cloud(graph, target)
    [moved], [entry] = result.graph.nodes, result.report.entries
    assert (moved.kind, entry.verdict) == (kind, "works_with_changes")
    assert catalog.databases.unknown_engine not in entry.differences
    # An Azure type is one engine, so only the other clouds need it as a setting.
    assert ("engine" in entry.settings_to_set) == (engine is not None)
    assert [setting.value for setting in moved.settings or []] == ([engine] if engine else [])


@pytest.mark.parametrize("engine", ["mysql", "postgres"])
def test_a_database_that_goes_around_the_clouds_comes_back_as_it_was(engine: str) -> None:
    graph = database(engine)
    route: list[Cloud] = ["azure", "gcp", "azure", "aws"]
    for target in route:
        graph = morph_cloud(graph, target).graph
    assert graph.nodes[0].kind == "aws_db_instance"
    assert [setting.value for setting in graph.nodes[0].settings or []] == [engine]


def test_mariadb_moves_to_mysql_and_says_that_it_is_different() -> None:
    [entry] = morph_cloud(database("mariadb"), "azure").report.entries
    assert (entry.new_kind, entry.verdict) == (
        "azurerm_mysql_flexible_server",
        "works_with_changes",
    )
    assert entry.differences[0].startswith("MariaDB and MySQL are different products")
    assert any(source.startswith("https://mariadb.com/") for source in entry.sources)
    assert any(source.startswith("https://learn.microsoft.com/") for source in entry.sources)
    assert morph_cloud(database("oracle-ee"), "azure").report.entries[0].sources == []


@pytest.mark.parametrize(
    ("graph", "shown"),
    [
        (database("oracle-ee"), "Oracle"),
        (database("sqlserver-web"), "SQL Server"),
        (
            database(
                "", "google_sql_database_instance", database_version="SQLSERVER_2022_STANDARD"
            ),
            "SQL Server",
        ),
        (database("db2-se"), "Db2"),
        (database("something-new"), '"something-new"'),
    ],
)
def test_an_engine_without_a_match_is_named_and_not_replaced(graph: Graph, shown: str) -> None:
    result = morph_cloud(graph, "azure")
    [entry] = result.report.entries
    assert result.graph == graph
    assert entry.verdict == "unsupported"
    assert entry.differences == [
        f"This database runs {shown}, which cannot be moved to another cloud here yet."
    ]


def test_an_engine_that_is_not_known_is_said_first() -> None:
    for graph in (database(""), database("${var.engine}")):
        [entry] = morph_cloud(graph, "azure").report.entries
        assert entry.new_kind == "azurerm_postgresql_flexible_server"
        assert entry.differences[0] == catalog.databases.unknown_engine
        assert "engine" not in entry.settings_to_set


def test_a_piece_of_another_part_says_what_it_goes_with() -> None:
    graph = Graph(
        nodes=[
            node("listener", "aws_lb_listener", "aws"),
            node("name", "random_id", "other"),
            node("queue", "aws_mq_broker", "aws"),
        ]
    )
    entries = morph_cloud(graph, "azure").report.entries
    assert [entry.verdict for entry in entries] == ["unsupported"] * 3
    assert [entry.goes_with for entry in entries] == [
        "Goes with the load balancer. Set it up again there.",
        "Belongs to Terraform and works in any cloud.",
        None,
    ]
    assert morph_cloud(graph, "aws").report.entries[0].goes_with is None
