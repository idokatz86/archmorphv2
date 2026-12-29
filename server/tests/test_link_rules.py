from archmorph.capture import capture_terraform
from archmorph.link_rules import RULES


def links(text: str) -> set[tuple[str, str, str, str]]:
    graph = capture_terraform({"main.tf": text})
    return {(c.source, c.kind, c.target, c.kind_status) for c in graph.connections}


def test_every_rule_has_a_real_kind_and_a_join_names_its_source() -> None:
    for rule in RULES:
        assert rule.kind in {"needs", "sends_to", "placed_in"}
        assert not (rule.via and rule.turned)


def test_aws_route_with_listener_rule_and_attachments() -> None:
    found = links("""
resource "aws_lb" "front" {}
resource "aws_lb_listener" "web" { load_balancer_arn = aws_lb.front.arn }
resource "aws_lb_listener_rule" "api" {
  listener_arn = aws_lb_listener.web.arn
  action {
    forward {
      target_group { arn = aws_lb_target_group.api.arn }
    }
  }
}
resource "aws_lb_target_group" "api" {}
resource "aws_instance" "vm" {}
resource "aws_lb_target_group_attachment" "vm" {
  target_group_arn = aws_lb_target_group.api.arn
  target_id        = aws_instance.vm.id
}
resource "aws_autoscaling_group" "pool" {}
resource "aws_autoscaling_attachment" "pool" {
  autoscaling_group_name = aws_autoscaling_group.pool.name
  lb_target_group_arn    = aws_lb_target_group.api.arn
}
""")
    assert found == {
        ("aws_lb.front", "sends_to", "aws_lb_listener.web", "observed"),
        ("aws_lb_listener.web", "sends_to", "aws_lb_listener_rule.api", "observed"),
        ("aws_lb_listener_rule.api", "sends_to", "aws_lb_target_group.api", "observed"),
        ("aws_lb_target_group.api", "sends_to", "aws_instance.vm", "observed"),
        ("aws_lb_target_group.api", "sends_to", "aws_autoscaling_group.pool", "observed"),
    }


def test_a_join_gives_its_own_line_as_evidence() -> None:
    graph = capture_terraform(
        {
            "main.tf": """resource "aws_lb_target_group" "api" {}
resource "aws_instance" "vm" {}
resource "aws_lb_target_group_attachment" "vm" {
  target_group_arn = aws_lb_target_group.api.arn
  target_id        = aws_instance.vm.id
}
"""
        }
    )
    assert "aws_lb_target_group_attachment.vm" in {node.id for node in graph.nodes}
    [link] = graph.connections
    assert (link.source, link.target, link.evidence.source) == (
        "aws_lb_target_group.api",
        "aws_instance.vm",
        "main.tf:5",
    )


def test_an_azure_address_pool_without_a_rule_hangs_under_its_load_balancer() -> None:
    found = links("""
resource "azurerm_lb" "front" {}
resource "azurerm_lb_backend_address_pool" "shop" { loadbalancer_id = azurerm_lb.front.id }
resource "azurerm_linux_virtual_machine_scale_set" "shop" {
  network_interface {
    ip_configuration {
      load_balancer_backend_address_pool_ids = [azurerm_lb_backend_address_pool.shop.id]
    }
  }
}
""")
    assert found == {
        ("azurerm_lb.front", "sends_to", "azurerm_lb_backend_address_pool.shop", "observed"),
        (
            "azurerm_lb_backend_address_pool.shop",
            "sends_to",
            "azurerm_linux_virtual_machine_scale_set.shop",
            "observed",
        ),
    }


def test_azure_front_door_route() -> None:
    found = links("""
resource "azurerm_cdn_frontdoor_endpoint" "web" {}
resource "azurerm_cdn_frontdoor_origin_group" "web" {}
resource "azurerm_cdn_frontdoor_origin" "app" {
  cdn_frontdoor_origin_group_id = azurerm_cdn_frontdoor_origin_group.web.id
  host_name                     = azurerm_linux_web_app.app.default_hostname
}
resource "azurerm_cdn_frontdoor_route" "web" {
  cdn_frontdoor_endpoint_id     = azurerm_cdn_frontdoor_endpoint.web.id
  cdn_frontdoor_origin_group_id = azurerm_cdn_frontdoor_origin_group.web.id
}
resource "azurerm_linux_web_app" "app" {}
""")
    assert {(source, kind, target) for source, kind, target, _ in found} == {
        ("azurerm_cdn_frontdoor_endpoint.web", "sends_to", "azurerm_cdn_frontdoor_route.web"),
        ("azurerm_cdn_frontdoor_route.web", "sends_to", "azurerm_cdn_frontdoor_origin_group.web"),
        ("azurerm_cdn_frontdoor_origin_group.web", "sends_to", "azurerm_cdn_frontdoor_origin.app"),
        ("azurerm_cdn_frontdoor_origin.app", "sends_to", "azurerm_linux_web_app.app"),
    }


def test_google_url_map_path_rules_and_instance_groups() -> None:
    found = links("""
resource "google_compute_url_map" "web" {
  default_service = google_compute_backend_service.web.id
  path_matcher {
    path_rule { service = google_compute_backend_service.api.id }
  }
}
resource "google_compute_backend_service" "web" {
  backend { group = google_compute_instance_group.web.id }
}
resource "google_compute_backend_service" "api" {}
resource "google_compute_instance_group" "web" {
  instances = [google_compute_instance.vm.self_link]
}
resource "google_compute_instance" "vm" {}
""")
    assert {(source, kind, target) for source, kind, target, _ in found} == {
        ("google_compute_url_map.web", "sends_to", "google_compute_backend_service.web"),
        ("google_compute_url_map.web", "sends_to", "google_compute_backend_service.api"),
        ("google_compute_backend_service.web", "sends_to", "google_compute_instance_group.web"),
        ("google_compute_instance_group.web", "sends_to", "google_compute_instance.vm"),
    }


def test_placement_in_namespaces_servers_and_clusters() -> None:
    found = links("""
resource "azurerm_servicebus_namespace" "bus" {}
resource "azurerm_servicebus_queue" "q" { namespace_id = azurerm_servicebus_namespace.bus.id }
resource "azurerm_mssql_server" "sql" {}
resource "azurerm_mssql_database" "db" { server_id = azurerm_mssql_server.sql.id }
resource "aws_eks_cluster" "k" {}
resource "aws_eks_node_group" "n" { cluster_name = aws_eks_cluster.k.name }
""")
    assert {(source, kind, target) for source, kind, target, _ in found} == {
        ("azurerm_servicebus_queue.q", "placed_in", "azurerm_servicebus_namespace.bus"),
        ("azurerm_mssql_database.db", "placed_in", "azurerm_mssql_server.sql"),
        ("aws_eks_node_group.n", "placed_in", "aws_eks_cluster.k"),
    }


def test_depends_on_is_unknown_unless_a_rule_links_the_same_parts() -> None:
    found = links("""
resource "aws_lb_target_group" "api" {}
resource "aws_s3_bucket" "logs" {}
resource "aws_ecs_service" "api" {
  depends_on = [aws_s3_bucket.logs, aws_lb_target_group.api]
  load_balancer { target_group_arn = aws_lb_target_group.api.arn }
}
""")
    assert found == {
        ("aws_ecs_service.api", "unknown", "aws_s3_bucket.logs", "observed"),
        ("aws_lb_target_group.api", "sends_to", "aws_ecs_service.api", "observed"),
    }


def test_two_rules_on_one_pair_give_two_links() -> None:
    graph = capture_terraform(
        {
            "main.tf": """resource "azurerm_resource_group" "rg" {}
resource "azurerm_cdn_frontdoor_origin" "app" {
  resource_group_name = azurerm_resource_group.rg.name
  host_name           = azurerm_resource_group.rg.name
}
"""
        }
    )
    assert {(c.source, c.kind, c.target) for c in graph.connections} == {
        ("azurerm_cdn_frontdoor_origin.app", "placed_in", "azurerm_resource_group.rg"),
        ("azurerm_cdn_frontdoor_origin.app", "sends_to", "azurerm_resource_group.rg"),
    }
    assert len({c.id for c in graph.connections}) == 2


def test_running_parts_need_what_they_name_and_the_rest_is_unknown() -> None:
    found = links("""
locals { db = aws_db_instance.orders.address }
resource "aws_db_instance" "orders" {}
resource "aws_lambda_function" "api" {
  environment { variables = { DB = local.db, Q = aws_sqs_queue.jobs.url } }
}
resource "aws_sqs_queue" "jobs" {}
resource "aws_s3_bucket" "logs" {}
resource "aws_s3_bucket_policy" "logs" { bucket = aws_s3_bucket.logs.id }
""")
    assert found == {
        ("aws_lambda_function.api", "needs", "aws_db_instance.orders", "inferred"),
        ("aws_lambda_function.api", "needs", "aws_sqs_queue.jobs", "inferred"),
        ("aws_s3_bucket_policy.logs", "unknown", "aws_s3_bucket.logs", "observed"),
    }


def test_identity_and_permissions_keep_the_meaning_of_a_link_without_kind() -> None:
    found = links("""
resource "aws_iam_role" "app" {}
resource "aws_lambda_function" "app" { role = aws_iam_role.app.arn }
""")
    assert found == {("aws_lambda_function.app", "needs", "aws_iam_role.app", "inferred")}


def test_the_content_of_a_dynamic_block_has_the_path_of_the_block() -> None:
    found = links("""
resource "aws_lb_target_group" "api" {}
resource "aws_ecs_service" "api" {
  dynamic "load_balancer" {
    for_each = [1]
    iterator = aws_lb_target_group
    content {
      target_group_arn = aws_lb_target_group.api.arn
      container_name   = load_balancer.value
    }
  }
  dynamic "load_balancer" {
    for_each = [aws_lb_target_group.api.arn]
    content { target_group_arn = load_balancer.value }
  }
}
""")
    assert found == {("aws_ecs_service.api", "unknown", "aws_lb_target_group.api", "observed")}
    found = links("""
resource "aws_lb_target_group" "api" {}
resource "aws_ecs_service" "api" {
  dynamic "load_balancer" {
    for_each = [1]
    content { target_group_arn = aws_lb_target_group.api.arn }
  }
}
""")
    assert found == {("aws_lb_target_group.api", "sends_to", "aws_ecs_service.api", "observed")}
