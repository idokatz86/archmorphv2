from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from archmorph.app import create_app
from archmorph.catalog import Catalog, catalog, lookup_terraform_type, resolve_terraform_type


def catalog_data() -> dict[str, Any]:
    return catalog.model_dump(mode="json")


def test_catalog_contents_and_lookup() -> None:
    assert len(catalog.capabilities) == 27
    resource_types = set()
    for capability in catalog.capabilities:
        assert set(capability.services) == {"aws", "azure", "gcp"}
        assert len(capability.comparisons) == 3
        assert {frozenset(pair.clouds) for pair in capability.comparisons} == {
            frozenset(("aws", "azure")),
            frozenset(("aws", "gcp")),
            frozenset(("azure", "gcp")),
        }
        for comparison in capability.comparisons:
            assert comparison.verdict in {"equivalent", "works_with_changes"}
            assert comparison.differences
            assert all(difference.strip() for difference in comparison.differences)
        for cloud, service in capability.services.items():
            assert str(service.documentation).startswith("https://")
            if service.terraform_type != "google_compute_backend_service":
                assert service.scaling.mode != "unknown"
            assert service.scaling.note.strip()
            assert service.terraform_type not in resource_types
            resource_types.add(service.terraform_type)
            assert lookup_terraform_type(service.terraform_type) == capability
            assert resolve_terraform_type(service.terraform_type) == (capability, cloud)
            for other_type in service.other_types:
                assert other_type not in resource_types
                resource_types.add(other_type)
                assert lookup_terraform_type(other_type) == capability
                assert resolve_terraform_type(other_type) == (capability, cloud)

    assert lookup_terraform_type("aws_unknown") is None
    assert resolve_terraform_type("aws_unknown") is None
    assert lookup_terraform_type(" AWS_LAMBDA_FUNCTION ") is None


def test_aws_to_azure_cache_engine_migration() -> None:
    capability = next(item for item in catalog.capabilities if item.name == "in_memory_cache")
    comparison = next(
        pair for pair in capability.comparisons if set(pair.clouds) == {"aws", "azure"}
    )
    difference = " ".join(comparison.differences)

    assert "Valkey" in difference
    assert "Redis OSS" in difference
    assert "Redis Enterprise" in difference
    assert "engine change" in difference
    assert "compatibility" in difference


@pytest.mark.parametrize(
    "terraform_type",
    ["azurerm_servicebus_queue", "azurerm_servicebus_topic", "google_bigquery_dataset"],
)
def test_plan_dependent_scaling_is_configured(terraform_type: str) -> None:
    match = resolve_terraform_type(terraform_type)
    assert match is not None
    capability, cloud = match
    assert capability.services[cloud].scaling.mode == "configured"


@pytest.mark.parametrize(
    ("terraform_type", "mode", "note_fragment"),
    [
        ("azurerm_container_app", "automatic", "HTTP ingress"),
        ("aws_efs_file_system", "configured", "Elastic throughput"),
        ("azurerm_nat_gateway", "automatic", "SNAT port"),
        ("aws_db_instance", "fixed", "Aurora Serverless v2"),
        ("google_compute_backend_service", "unknown", "only apply when CDN is enabled"),
    ],
)
def test_scaling_facts_match_service_behavior(
    terraform_type: str, mode: str, note_fragment: str
) -> None:
    match = resolve_terraform_type(terraform_type)
    assert match is not None
    capability, cloud = match
    scaling = capability.services[cloud].scaling
    assert scaling.mode == mode
    assert note_fragment in scaling.note


@pytest.mark.parametrize(
    ("other_type", "capability_name"),
    [
        ("aws_rds_cluster", "postgresql_database"),
        ("aws_alb", "load_balancer"),
        ("azurerm_windows_virtual_machine", "virtual_machine"),
        ("google_cloud_run_service", "serverless_container"),
    ],
)
def test_lookup_finds_other_terraform_types(other_type: str, capability_name: str) -> None:
    capability = lookup_terraform_type(other_type)

    assert capability is not None
    assert capability.name == capability_name


def test_postgresql_engine_assumption_is_first_in_both_directions() -> None:
    for original_type, target in [
        ("aws_db_instance", "azure"),
        ("aws_rds_cluster", "azure"),
        ("aws_rds_cluster", "gcp"),
        ("google_sql_database_instance", "aws"),
        ("azurerm_postgresql_flexible_server", "aws"),
        ("azurerm_postgresql_flexible_server", "gcp"),
    ]:
        data = catalog_data()
        capability = next(
            item for item in data["capabilities"] if item["name"] == "postgresql_database"
        )
        source_cloud = next(
            cloud
            for cloud, service in capability["services"].items()
            if original_type in [service["terraform_type"], *service["other_types"]]
        )
        graph: dict[str, Any] = {
            "nodes": [
                {
                    "id": "db",
                    "name": "Database",
                    "kind": original_type,
                    "provider": source_cloud,
                    "region": "region",
                    "zones": [],
                    "evidence": {"source": "terraform", "status": "observed"},
                }
            ]
        }
        response = TestClient(create_app()).post(
            "/api/morph/cloud",
            json={"graph": graph, "target_cloud": target},
        )
        assert response.status_code == 200
        first = response.json()["report"]["entries"][0]["differences"][0]
        # Only the Azure type says by itself that it is PostgreSQL.
        assert (first == catalog.databases.unknown_engine) == (
            original_type != "azurerm_postgresql_flexible_server"
        )


def test_corrected_catalog_targets_and_unsupported_mysql() -> None:
    logging_bucket = lookup_terraform_type("google_logging_project_bucket_config")
    assert logging_bucket is not None and logging_bucket.name == "log_store"
    warehouse = lookup_terraform_type("azurerm_synapse_sql_pool")
    assert warehouse is not None and warehouse.name == "data_warehouse"
    for kind in (
        "google_logging_log_bucket",
        "aws_rds_cluster_instance",
        "google_sql_source_representation_instance",
        "azurerm_synapse_workspace",
    ):
        assert resolve_terraform_type(kind) is None
    assert "mysql_database" not in {item["name"] for item in catalog_data()["capabilities"]}
    for comparison in warehouse.comparisons:
        if "azure" in comparison.clouds:
            assert "SQL pool" in " ".join(comparison.differences)


@pytest.mark.parametrize(
    ("name", "clouds", "fragments"),
    [
        ("load_balancer", {"aws", "azure"}, ["layer 7", "Application Gateway is the closer"]),
        ("nat_gateway", {"aws", "azure"}, ["zonal and regional NAT gateways"]),
        ("cdn", {"aws", "gcp"}, ["assumes Cloud CDN is enabled"]),
    ],
)
def test_facts_that_were_wrong_before(name: str, clouds: set[str], fragments: list[str]) -> None:
    capability = next(item for item in catalog.capabilities if item.name == name)
    comparison = next(item for item in capability.comparisons if set(item.clouds) == clouds)
    assert all(fragment in comparison.differences[0] for fragment in fragments)


def test_products_without_a_match_are_shown_but_never_moved() -> None:
    types = [item for product in catalog.products for item in product.terraform_types]
    assert "azurerm_linux_web_app" in types
    # MySQL has its own name and icon, and moves with the databases.
    types.remove("azurerm_mysql_flexible_server")
    assert all(resolve_terraform_type(terraform_type) is None for terraform_type in types)


def test_api_serves_catalog_before_static_files(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("web")
    response = TestClient(create_app(tmp_path)).get("/api/catalog")

    assert response.status_code == 200
    assert response.json() == catalog_data()
    assert response.json()["last_verified"]


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_capability",
        "duplicate_capability",
        "missing_cloud",
        "duplicate_resource",
        "wrong_resource_provider",
        "duplicate_other_resource",
        "duplicate_pair",
        "same_cloud_pair",
        "missing_difference",
        "blank_difference",
        "invalid_verdict",
        "insecure_link",
        "missing_scaling",
        "invalid_scaling",
        "blank_scaling_note",
        "duplicate_product_resource",
        "wrong_product_provider",
        "unsafe_product_icon",
    ],
)
def test_invalid_catalog_is_rejected(mutation: str) -> None:
    data = deepcopy(catalog_data())
    capabilities = data["capabilities"]
    first = capabilities[0]
    if mutation == "missing_capability":
        capabilities.pop()
    elif mutation == "duplicate_capability":
        capabilities[-1] = deepcopy(first)
    elif mutation == "missing_cloud":
        del first["services"]["gcp"]
    elif mutation == "duplicate_resource":
        capabilities[1]["services"]["aws"]["terraform_type"] = first["services"]["aws"][
            "terraform_type"
        ]
    elif mutation == "wrong_resource_provider":
        first["services"]["aws"]["terraform_type"] = "google_compute_instance"
    elif mutation == "duplicate_other_resource":
        capabilities[1]["services"]["aws"]["other_types"] = [
            first["services"]["aws"]["terraform_type"]
        ]
    elif mutation == "duplicate_pair":
        first["comparisons"][1] = deepcopy(first["comparisons"][0])
    elif mutation == "same_cloud_pair":
        first["comparisons"][0]["clouds"] = ["aws", "aws"]
    elif mutation == "missing_difference":
        first["comparisons"][0]["differences"] = []
    elif mutation == "blank_difference":
        first["comparisons"][0]["differences"] = ["  "]
    elif mutation == "invalid_verdict":
        first["comparisons"][0]["verdict"] = "unsupported"
    elif mutation == "insecure_link":
        first["services"]["aws"]["documentation"] = "http://example.com"
    elif mutation == "missing_scaling":
        del first["services"]["aws"]["scaling"]
    elif mutation == "invalid_scaling":
        first["services"]["aws"]["scaling"]["mode"] = "sometimes"
    elif mutation == "blank_scaling_note":
        first["services"]["aws"]["scaling"]["note"] = "  "
    elif mutation == "duplicate_product_resource":
        data["products"][0]["terraform_types"] = [first["services"]["aws"]["terraform_type"]]
    elif mutation == "wrong_product_provider":
        data["products"][0]["terraform_types"] = ["google_compute_instance_template"]
    elif mutation == "unsafe_product_icon":
        data["products"][0]["icon"] = "../secret"

    with pytest.raises(ValidationError):
        Catalog.model_validate(data)
