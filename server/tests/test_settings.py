from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from archmorph.app import create_app
from archmorph.capture import CaptureError, capture_terraform
from archmorph.compare import compare_graphs
from archmorph.graph import Graph, Node, Setting
from archmorph.morph import morph_cloud


def settings_of(text: str) -> list[tuple[str, Any, str | None, str]]:
    graph = capture_terraform({"main.tf": text})
    assert len(graph.nodes) == 1
    assert graph.nodes[0].settings is not None
    return [(item.name, item.value, item.ports, item.source) for item in graph.nodes[0].settings]


@pytest.mark.parametrize(
    ("kind", "body", "expected"),
    [
        (
            "aws_db_instance",
            """
  publicly_accessible = true
  storage_encrypted = false
  deletion_protection = true
  backup_retention_period = 7
  multi_az = true
  engine = "postgres"
  engine_version = "15.4"
  instance_class = "db.t3.micro"
""",
            {
                "public_access": True,
                "encryption": False,
                "deletion_protection": True,
                "backup_retention_days": 7,
                "multi_zone": True,
                "engine": "postgres",
                "engine_version": "15.4",
                "size": "db.t3.micro",
            },
        ),
        (
            "aws_rds_cluster",
            'db_cluster_instance_class = "db.r6g.large"\n  engine = "aurora-mysql"',
            {"size": "db.r6g.large", "engine": "aurora-mysql"},
        ),
        ("aws_instance", 'instance_type = "t3.micro"', {"size": "t3.micro"}),
        ("aws_autoscaling_group", "desired_capacity = 3", {"copies": 3}),
        ("aws_ecs_service", "desired_count = 2", {"copies": 2}),
        ("aws_ebs_volume", "encrypted = true", {"encryption": True}),
        ("aws_dynamodb_table", "deletion_protection_enabled = true", {"deletion_protection": True}),
        (
            "aws_elasticache_replication_group",
            """
  at_rest_encryption_enabled = true
  multi_az_enabled = false
  snapshot_retention_limit = 5
  engine = "redis"
  engine_version = "7.1"
  node_type = "cache.t3.micro"
  num_cache_clusters = 2
""",
            {
                "encryption": True,
                "multi_zone": False,
                "backup_retention_days": 5,
                "engine": "redis",
                "engine_version": "7.1",
                "size": "cache.t3.micro",
                "copies": 2,
            },
        ),
        (
            "azurerm_postgresql_flexible_server",
            """
  public_network_access_enabled = false
  version = "16"
  sku_name = "GP_Standard_D2s_v3"
  backup_retention_days = 14
  high_availability {
    mode = "ZoneRedundant"
  }
""",
            {
                "public_access": False,
                "engine_version": "16",
                "size": "GP_Standard_D2s_v3",
                "backup_retention_days": 14,
                "multi_zone": True,
            },
        ),
        (
            "azurerm_mysql_flexible_server",
            'high_availability {\n    mode = "SameZone"\n  }',
            {"multi_zone": False},
        ),
        (
            "azurerm_mssql_server",
            'public_network_access_enabled = true\n  version = "12.0"',
            {"public_access": True, "engine_version": "12.0"},
        ),
        (
            "azurerm_mssql_database",
            """
  sku_name = "S0"
  zone_redundant = true
  transparent_data_encryption_enabled = true
  short_term_retention_policy {
    retention_days = 7
  }
""",
            {"size": "S0", "multi_zone": True, "encryption": True, "backup_retention_days": 7},
        ),
        (
            "azurerm_storage_account",
            "public_network_access_enabled = false",
            {"public_access": False},
        ),
        (
            "azurerm_key_vault",
            "public_network_access_enabled = true\n  purge_protection_enabled = true",
            {"public_access": True, "deletion_protection": True},
        ),
        ("azurerm_linux_virtual_machine", 'size = "Standard_B2s"', {"size": "Standard_B2s"}),
        ("azurerm_windows_virtual_machine", 'size = "Standard_B2s"', {"size": "Standard_B2s"}),
        (
            "azurerm_linux_virtual_machine_scale_set",
            'sku = "Standard_B2s"\n  instances = 3',
            {"size": "Standard_B2s", "copies": 3},
        ),
        (
            "azurerm_kubernetes_cluster",
            'default_node_pool {\n    vm_size = "Standard_D2s_v3"\n    node_count = 3\n  }',
            {"size": "Standard_D2s_v3", "copies": 3},
        ),
        (
            "google_sql_database_instance",
            """
  database_version = "POSTGRES_15"
  deletion_protection = true
  settings {
    tier = "db-custom-2-7680"
    availability_type = "REGIONAL"
    ip_configuration {
      ipv4_enabled = false
    }
  }
""",
            {
                "engine_version": "POSTGRES_15",
                "deletion_protection": True,
                "size": "db-custom-2-7680",
                "multi_zone": True,
                "public_access": False,
            },
        ),
        (
            "google_compute_instance",
            'machine_type = "e2-medium"\n  deletion_protection = false',
            {"size": "e2-medium", "deletion_protection": False},
        ),
        ("google_compute_instance_group_manager", "target_size = 4", {"copies": 4}),
        ("google_compute_region_instance_group_manager", "target_size = 4", {"copies": 4}),
        (
            "google_container_node_pool",
            'node_count = 2\n  node_config {\n    machine_type = "e2-standard-4"\n  }',
            {"copies": 2, "size": "e2-standard-4"},
        ),
        ("google_container_cluster", "deletion_protection = true", {"deletion_protection": True}),
        (
            "google_storage_bucket",
            'public_access_prevention = "enforced"',
            {"public_access": False},
        ),
        (
            "google_redis_instance",
            'tier = "STANDARD_HA"\n  redis_version = "REDIS_7_0"',
            {"multi_zone": True, "engine_version": "REDIS_7_0"},
        ),
    ],
)
def test_capture_reads_each_supported_setting(
    kind: str, body: str, expected: dict[str, Any]
) -> None:
    found = settings_of(f'resource "{kind}" "item" {{\n  {body}\n}}\n')

    assert {name: value for name, value, _, _ in found} == expected
    assert all(source.startswith("main.tf:") and source != "main.tf:1" for *_, source in found)


def test_each_setting_records_its_line() -> None:
    found = settings_of(
        'resource "aws_db_instance" "db" {\n  engine = "mysql"\n  multi_az = true\n}'
    )

    assert found == [
        ("multi_zone", True, None, "main.tf:3"),
        ("engine", "mysql", None, "main.tf:2"),
    ]


def test_no_secret_or_other_attribute_is_read() -> None:
    graph = capture_terraform(
        {
            "main.tf": """
resource "aws_db_instance" "db" {
  password = "hunter2-secret"
  username = "admin"
  tags = { owner = "team" }
  engine = "postgres"
}
"""
        }
    )

    text = graph.model_dump_json()
    assert "hunter2" not in text
    assert "admin" not in text
    assert graph.nodes[0].settings is not None
    assert [setting.name for setting in graph.nodes[0].settings] == ["engine"]


def test_value_that_is_not_plain_is_not_known() -> None:
    found = settings_of(
        """resource "aws_db_instance" "db" {
  publicly_accessible = var.public
  engine_version = "${var.major}.1"
  backup_retention_period = local.days
  multi_az = "maybe"
  storage_encrypted = "true"
}"""
    )

    assert [(name, value) for name, value, _, _ in found] == [
        ("public_access", None),
        ("encryption", True),
        ("backup_retention_days", None),
        ("multi_zone", None),
        ("engine_version", None),
    ]


def test_word_outside_the_map_is_not_known() -> None:
    found = settings_of(
        'resource "google_storage_bucket" "b" {\n  public_access_prevention = "inherited"\n}'
    )

    assert found == [("public_access", None, None, "main.tf:2")]


def rules(text: str) -> list[tuple[Any, str | None]]:
    return [(value, ports) for name, value, ports, _ in settings_of(text) if name == "inbound_rule"]


def test_aws_security_group_ingress_rules() -> None:
    assert rules(
        """resource "aws_security_group" "web" {
  ingress {
    from_port = 22
    to_port = 22
    protocol = "tcp"
    cidr_blocks = ["0.0.0.0/0", var.office]
    ipv6_cidr_blocks = ["::/0"]
  }
  ingress {
    from_port = 0
    to_port = 0
    protocol = "-1"
    security_groups = ["sg-1"]
  }
  ingress {
    from_port = 80
    to_port = 443
    protocol = "tcp"
    cidr_blocks = ["10.0.0.0/8"]
  }
  egress {
    from_port = 0
    to_port = 0
    protocol = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
  dynamic "ingress" {
    for_each = var.rules
    content {}
  }
}"""
    ) == [
        ("0.0.0.0/0", "22"),
        ("::/0", "22"),
        (None, "22"),
        ("10.0.0.0/8", "80-443"),
        (None, None),
    ]


def test_values_in_quotes_and_labels_without_them_are_read() -> None:
    assert rules(
        """resource "aws_security_group" "web" {
  ingress {
    protocol    = "tcp"
    from_port   = "22"
    to_port     = "22"
    cidr_blocks = ["0.0.0.0/0"]
  }
  dynamic ingress {
    for_each = var.rules
    content {}
  }
}
"""
    ) == [("0.0.0.0/0", "22"), (None, None)]
    assert rules(
        """resource "google_compute_firewall" "web" {
  disabled      = "false"
  source_ranges = ["0.0.0.0/0"]
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}
"""
    ) == [("0.0.0.0/0", "22")]


def test_aws_rule_resources() -> None:
    assert rules(
        """resource "aws_security_group_rule" "ssh" {
  type = "ingress"
  from_port = 22
  to_port = 22
  protocol = "tcp"
  cidr_blocks = ["0.0.0.0/0"]
}"""
    ) == [("0.0.0.0/0", "22")]
    assert (
        rules(
            """resource "aws_security_group_rule" "out" {
  type = "egress"
  from_port = 0
  to_port = 0
  protocol = "-1"
  cidr_blocks = ["0.0.0.0/0"]
}"""
        )
        == []
    )
    assert rules(
        """resource "aws_vpc_security_group_ingress_rule" "all" {
  ip_protocol = "-1"
  cidr_ipv4 = "0.0.0.0/0"
}"""
    ) == [("0.0.0.0/0", "all")]
    assert rules(
        """resource "aws_vpc_security_group_ingress_rule" "ssh" {
  ip_protocol = "tcp"
  from_port = var.port
  to_port = 22
  cidr_ipv4 = "0.0.0.0/0"
}"""
    ) == [("0.0.0.0/0", None)]


def test_azure_inbound_rules() -> None:
    assert rules(
        """resource "azurerm_network_security_group" "nsg" {
  security_rule {
    direction = "Inbound"
    access = "Allow"
    source_address_prefix = "*"
    destination_port_ranges = ["22", "3389"]
  }
  security_rule {
    direction = "Outbound"
    access = "Allow"
    source_address_prefix = "*"
    destination_port_range = "*"
  }
  security_rule {
    direction = "Inbound"
    access = "Deny"
    source_address_prefix = "*"
    destination_port_range = "*"
  }
}"""
    ) == [("*", "22"), ("*", "3389")]
    assert rules(
        """resource "azurerm_network_security_rule" "web" {
  direction = "Inbound"
  access = "Allow"
  source_address_prefixes = ["10.0.0.0/8"]
  destination_port_range = "*"
}"""
    ) == [("10.0.0.0/8", "all")]
    assert rules(
        """resource "azurerm_network_security_rule" "web" {
  direction = var.direction
  access = "Allow"
  source_address_prefix = "*"
  destination_port_range = "22"
}"""
    ) == [(None, None)]


def test_gcp_firewall_rules() -> None:
    assert rules(
        """resource "google_compute_firewall" "fw" {
  source_ranges = ["0.0.0.0/0"]
  allow {
    protocol = "tcp"
    ports = ["22", "80-443"]
  }
  allow {
    protocol = "icmp"
  }
  deny {
    protocol = "all"
  }
}"""
    ) == [("0.0.0.0/0", "22"), ("0.0.0.0/0", "80-443"), ("0.0.0.0/0", "all")]
    assert (
        rules(
            """resource "google_compute_firewall" "out" {
  direction = "EGRESS"
  destination_ranges = ["0.0.0.0/0"]
  allow {
    protocol = "all"
  }
}"""
        )
        == []
    )


def test_gcp_firewall_disabled_unknown_and_empty_ports() -> None:
    disabled = """resource "google_compute_firewall" "fw" {
  disabled = true
  direction = var.direction
  source_ranges = ["0.0.0.0/0"]
  allow {
    protocol = "tcp"
  }
}"""
    assert rules(disabled) == []
    assert rules(disabled.replace("disabled = true", "disabled = var.off")) == [(None, None)]
    assert rules(
        """resource "google_compute_firewall" "fw" {
  source_ranges = ["0.0.0.0/0"]
  allow {
    protocol = "tcp"
    ports = []
  }
}"""
    ) == [("0.0.0.0/0", "all")]


def test_gcp_deny_only_firewall_does_not_hide_an_opened_rule() -> None:
    deny_only = """resource "google_compute_firewall" "fw" {
  disabled = var.off
  source_ranges = ["0.0.0.0/0"]
  deny {
    protocol = "all"
  }
}"""
    opened = """resource "google_compute_firewall" "fw" {
  source_ranges = ["0.0.0.0/0"]
  allow {
    protocol = "tcp"
    ports = ["22"]
  }
}"""
    assert rules(deny_only) == []

    result = compare_graphs(
        capture_terraform({"main.tf": deny_only}), capture_terraform({"main.tf": opened})
    )

    [change] = result.nodes.changed[0].settings
    assert change.before is None
    assert change.after is not None
    assert (change.after.value, change.after.ports) == ("0.0.0.0/0", "22")


def test_azure_known_deny_wins_over_unknown_direction() -> None:
    assert (
        rules(
            """resource "azurerm_network_security_rule" "web" {
  direction = var.direction
  access = "Deny"
  source_address_prefix = "*"
  destination_port_range = "22"
}"""
        )
        == []
    )


def test_aws_empty_ingress_list_holds_no_rule() -> None:
    assert rules('resource "aws_security_group" "sg" {\n  ingress = []\n}') == []
    assert rules('resource "aws_security_group" "sg" {\n  ingress = [{ from_port = 22 }]\n}') == [
        (None, None)
    ]


def test_rule_expansion_is_limited_before_settings_are_made() -> None:
    prefixes = ", ".join(f'"10.0.{i}.0/24"' for i in range(20))
    ports = ", ".join(f'"{1000 + i}"' for i in range(20))
    rule_block = f"""  security_rule {{
    direction = "Inbound"
    access = "Allow"
    source_address_prefixes = [{prefixes}]
    destination_port_ranges = [{ports}]
  }}
"""
    with pytest.raises(CaptureError, match="at most 200 settings; this one has 400"):
        capture_terraform(
            {"main.tf": f'resource "azurerm_network_security_group" "nsg" {{\n{rule_block}}}\n'}
        )
    small = rule_block.replace(f"[{ports}]", '["22", "23", "24", "25", "26"]')
    with pytest.raises(CaptureError, match="at most 200 settings"):
        capture_terraform(
            {"main.tf": f'resource "azurerm_network_security_group" "nsg" {{\n{small * 3}}}\n'}
        )


def node_data(**extra: Any) -> dict[str, Any]:
    return {
        "id": "sg",
        "name": "sg",
        "kind": "aws_security_group",
        "provider": "aws",
        "evidence": {"source": "main.tf:1", "status": "observed"},
        **extra,
    }


def test_settings_are_optional_and_omitted_when_they_were_not_read() -> None:
    node = Node.model_validate(node_data())

    assert node.settings is None
    assert "settings" not in node.model_dump()


def test_a_closed_firewall_that_opens_is_reported_even_when_nothing_else_has_settings() -> None:
    closed = 'resource "aws_security_group" "web" { name = "web" }'
    opened = """resource "aws_security_group" "web" {
      ingress {
        from_port   = 22
        to_port     = 22
        protocol    = "tcp"
        cidr_blocks = ["0.0.0.0/0"]
      }
    }"""
    before = capture_terraform({"main.tf": closed})
    after = capture_terraform({"main.tf": opened})

    [change] = compare_graphs(before, after).nodes.changed
    assert [item.after and item.after.value for item in change.settings] == ["0.0.0.0/0"]

    before.nodes[0].settings = None  # a design saved before settings were read
    assert compare_graphs(before, after).nodes.changed == []


def test_unknown_setting_fields_and_names_are_refused() -> None:
    with pytest.raises(ValidationError):
        Node.model_validate(
            node_data(
                settings=[{"name": "engine", "value": "x", "source": "main.tf:2", "extra": 1}]
            )
        )
    with pytest.raises(ValidationError):
        Node.model_validate(
            node_data(settings=[{"name": "password", "value": "x", "source": "main.tf:2"}])
        )
    with pytest.raises(ValidationError):
        Node.model_validate(
            node_data(
                settings=[{"name": "engine", "value": "x", "ports": "22", "source": "main.tf:2"}]
            )
        )
    with pytest.raises(ValidationError):
        Node.model_validate(
            node_data(settings=[{"name": "engine", "value": {"a": 1}, "source": "main.tf:2"}])
        )


def graph_with(*settings: dict[str, Any]) -> Graph:
    return Graph.model_validate(
        {
            "nodes": [
                node_data(
                    settings=[{"source": "main.tf:2", "ports": None, **item} for item in settings]
                )
            ]
        }
    )


def rule(value: str | None, ports: str | None) -> dict[str, Any]:
    return {"name": "inbound_rule", "value": value, "ports": ports}


def test_compare_shows_a_firewall_opened_to_the_internet() -> None:
    result = compare_graphs(
        graph_with(rule("10.0.0.0/8", "22")),
        graph_with(rule("10.0.0.0/8", "22"), rule("0.0.0.0/0", "22")),
    )

    assert result.nodes.unchanged == 0
    [change] = result.nodes.changed
    assert change.fields == {}
    [setting] = change.settings
    assert setting.before is None
    assert setting.after == Setting(
        name="inbound_rule", value="0.0.0.0/0", ports="22", source="main.tf:2"
    )


def test_compare_shows_removed_rule_and_changed_values() -> None:
    result = compare_graphs(
        graph_with(rule("0.0.0.0/0", "22"), {"name": "encryption", "value": True}),
        graph_with({"name": "encryption", "value": False}),
    )

    [change] = result.nodes.changed
    assert [(item.name, item.before is None, item.after is None) for item in change.settings] == [
        ("inbound_rule", False, True),
        ("encryption", False, False),
    ]
    assert change.settings[1].before and change.settings[1].before.value is True
    assert change.settings[1].after and change.settings[1].after.value is False


def test_compare_ignores_settings_that_became_known_or_unknown() -> None:
    cases: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = [
        ([{"name": "encryption", "value": None}], [{"name": "encryption", "value": True}]),
        ([{"name": "encryption", "value": True}], [{"name": "encryption", "value": None}]),
        ([], [{"name": "encryption", "value": True}]),
        ([rule(None, None)], [rule("0.0.0.0/0", "22")]),
        ([rule("0.0.0.0/0", None)], [rule("0.0.0.0/0", "22")]),
        ([rule("0.0.0.0/0", "22")], [rule(None, "22")]),
    ]
    for before, after in cases:
        result = compare_graphs(graph_with(*before), graph_with(*after))
        assert result.nodes.changed == [], (before, after)
        assert result.nodes.unchanged == 1


def test_compare_still_shows_a_new_rule_next_to_an_unknown_one() -> None:
    result = compare_graphs(
        graph_with(rule(None, "443")),
        graph_with(rule(None, "443"), rule("0.0.0.0/0", "22")),
    )

    assert len(result.nodes.changed) == 1
    assert result.nodes.changed[0].settings[0].after is not None


def test_compare_lets_an_unknown_rule_stand_for_many() -> None:
    result = compare_graphs(
        graph_with(rule(None, None)),
        graph_with(rule("0.0.0.0/0", "22"), rule("10.0.0.0/8", "443")),
    )

    assert result.nodes.changed == []


def test_compare_skips_rules_when_a_design_records_no_settings() -> None:
    old = Graph.model_validate({"nodes": [node_data()]})
    opened = graph_with(rule("0.0.0.0/0", "22"))

    assert compare_graphs(old, opened).nodes.changed == []
    assert compare_graphs(opened, old).nodes.changed == []

    closed = Graph.model_validate({"nodes": [node_data(settings=[])]})
    [change] = compare_graphs(closed, opened).nodes.changed
    assert change.settings[0].after and change.settings[0].after.value == "0.0.0.0/0"


def test_compare_does_not_count_a_partly_known_rule_that_does_not_fit() -> None:
    result = compare_graphs(graph_with(rule(None, "443")), graph_with(rule("0.0.0.0/0", "22")))

    assert len(result.nodes.changed[0].settings) == 1


def test_morph_does_not_copy_settings_and_lists_them() -> None:
    graph = graph_with(rule("0.0.0.0/0", "22"))
    graph.nodes[0].kind = "aws_db_instance"
    assert graph.nodes[0].settings is not None
    graph.nodes[0].settings.append(Setting(name="engine", value="postgres", source="main.tf:3"))

    result = morph_cloud(graph, "azure")

    assert result.graph.nodes[0].settings is None
    # The Azure type is one engine, so there is no engine to set.
    assert result.report.entries[0].settings_to_set == ["inbound_rule"]
    assert morph_cloud(graph, "aws").graph.nodes[0].settings == graph.nodes[0].settings
    assert morph_cloud(graph, "aws").report.entries[0].settings_to_set == []


def test_rest_compare_returns_setting_changes() -> None:
    client = TestClient(create_app())
    before = graph_with(rule("10.0.0.0/8", "22")).model_dump(mode="json")
    after = graph_with(rule("0.0.0.0/0", "22")).model_dump(mode="json")

    response = client.post("/api/compare", json={"before": before, "after": after})

    assert response.status_code == 200
    settings = response.json()["nodes"]["changed"][0]["settings"]
    assert [(item["before"], item["after"] and item["after"]["value"]) for item in settings] == [
        (None, "0.0.0.0/0"),
        (settings[1]["before"], None),
    ]
