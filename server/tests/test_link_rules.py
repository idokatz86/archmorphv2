import pytest

from archmorph.capture import CaptureError, capture_terraform
from archmorph.link_rules import MAX_NAME, RULES, _rules_for
from archmorph.stress import Failure, analyze_failure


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


def test_a_front_door_route_does_not_skip_its_origin_group() -> None:
    found = links("""
resource "azurerm_cdn_frontdoor_origin_group" "web" {}
resource "azurerm_cdn_frontdoor_origin" "app" {
  cdn_frontdoor_origin_group_id = azurerm_cdn_frontdoor_origin_group.web.id
  origin_host_header            = azurerm_linux_web_app.app.default_hostname
}
resource "azurerm_cdn_frontdoor_route" "web" {
  cdn_frontdoor_origin_group_id = azurerm_cdn_frontdoor_origin_group.web.id
  cdn_frontdoor_origin_ids      = [azurerm_cdn_frontdoor_origin.app.id]
}
resource "azurerm_linux_web_app" "app" {}
""")
    assert {(source, kind, target) for source, kind, target, _ in found} == {
        ("azurerm_cdn_frontdoor_route.web", "sends_to", "azurerm_cdn_frontdoor_origin_group.web"),
        ("azurerm_cdn_frontdoor_origin_group.web", "sends_to", "azurerm_cdn_frontdoor_origin.app"),
        ("azurerm_cdn_frontdoor_route.web", "unknown", "azurerm_cdn_frontdoor_origin.app"),
        ("azurerm_cdn_frontdoor_origin.app", "unknown", "azurerm_linux_web_app.app"),
    }


def test_a_rule_still_matches_after_an_earlier_reference_to_the_same_part() -> None:
    found = links("""
resource "aws_ecs_task_definition" "app" {}
resource "aws_ecs_service" "app" {
  tags            = { task = aws_ecs_task_definition.app.arn }
  task_definition = aws_ecs_task_definition.app.arn
}
""")
    assert found == {("aws_ecs_service.app", "needs", "aws_ecs_task_definition.app", "observed")}


def test_a_worked_out_need_against_the_direction_of_a_rule_stays() -> None:
    found = links("""
resource "aws_sns_topic" "paid" {}
resource "aws_lambda_function" "send" {
  environment { variables = { TOPIC = aws_sns_topic.paid.arn } }
}
resource "aws_sns_topic_subscription" "send" {
  topic_arn = aws_sns_topic.paid.arn
  endpoint  = aws_lambda_function.send.arn
}
""")
    assert found == {
        ("aws_sns_topic.paid", "sends_to", "aws_lambda_function.send", "observed"),
        ("aws_lambda_function.send", "needs", "aws_sns_topic.paid", "inferred"),
    }


def test_address_pools_under_several_load_balancers_keep_their_links() -> None:
    found = links("""
locals { lb = var.blue ? azurerm_lb.blue.id : azurerm_lb.green.id }
resource "azurerm_lb" "blue" {}
resource "azurerm_lb" "green" {}
resource "azurerm_lb_backend_address_pool" "shop" { loadbalancer_id = local.lb }
""")
    assert {(source, kind, target) for source, kind, target, _ in found} == {
        ("azurerm_lb.blue", "sends_to", "azurerm_lb_backend_address_pool.shop"),
        ("azurerm_lb.green", "sends_to", "azurerm_lb_backend_address_pool.shop"),
    }


def test_a_running_part_needs_the_secret_version_it_names() -> None:
    found = links("""
resource "aws_secretsmanager_secret_version" "db" {}
resource "aws_lambda_function" "api" {
  environment { variables = { DB = aws_secretsmanager_secret_version.db.arn } }
}
""")
    assert found == {
        ("aws_lambda_function.api", "needs", "aws_secretsmanager_secret_version.db", "inferred")
    }


def test_a_join_that_would_make_too_many_links_is_refused() -> None:
    count = 80
    text = "".join(
        f'resource "aws_instance" "vm{n}" {{}}\nresource "aws_lb_target_group" "tg{n}" {{}}\n'
        for n in range(count)
    )
    targets = ", ".join(f"aws_instance.vm{n}.id" for n in range(count))
    groups = ", ".join(f"aws_lb_target_group.tg{n}.arn" for n in range(count))
    text += f"""resource "aws_lb_target_group_attachment" "all" {{
  target_group_arn = [{groups}]
  target_id        = [{targets}]
}}
"""
    with pytest.raises(CaptureError, match="at most 5,000 links"):
        capture_terraform({"main.tf": text})


def test_weighted_routes_and_auto_scaling_subnets_have_a_meaning() -> None:
    found = links("""
resource "google_compute_backend_service" "a" {}
resource "google_compute_backend_service" "b" {}
resource "google_compute_url_map" "shop" {
  default_route_action {
    weighted_backend_services { backend_service = google_compute_backend_service.a.id }
  }
  path_matcher {
    path_rule {
      route_action {
        weighted_backend_services { backend_service = google_compute_backend_service.b.id }
      }
    }
  }
}
resource "aws_subnet" "app" {}
resource "aws_autoscaling_group" "app" { vpc_zone_identifier = [aws_subnet.app.id] }
""")
    assert {(source, kind, target) for source, kind, target, _ in found} == {
        ("google_compute_url_map.shop", "sends_to", "google_compute_backend_service.a"),
        ("google_compute_url_map.shop", "sends_to", "google_compute_backend_service.b"),
        ("aws_autoscaling_group.app", "placed_in", "aws_subnet.app"),
    }


def test_a_joining_part_stays_the_evidence_of_its_link() -> None:
    graph = capture_terraform(
        {
            "main.tf": """resource "aws_lambda_function" "send" {}
resource "aws_sns_topic" "paid" {
  tags = { reader = aws_lambda_function.send.function_name }
}
resource "aws_sns_topic_subscription" "send" {
  topic_arn = aws_sns_topic.paid.arn
  endpoint  = aws_lambda_function.send.arn
}
"""
        }
    )
    [link] = graph.connections
    assert (link.kind, link.evidence.source) == ("sends_to", "main.tf:7")


def kinds(text: str) -> set[tuple[str, str, str]]:
    return {(source, kind, target) for source, kind, target, _ in links(text)}


def test_an_http_api_sends_requests_through_its_route_to_the_function() -> None:
    assert kinds("""
resource "aws_apigatewayv2_api" "shop" {}
resource "aws_apigatewayv2_route" "pay" {
  api_id = aws_apigatewayv2_api.shop.id
  target = "integrations/${aws_apigatewayv2_integration.pay.id}"
}
resource "aws_apigatewayv2_integration" "pay" {
  api_id          = aws_apigatewayv2_api.shop.id
  integration_uri = aws_lambda_function.pay.invoke_arn
}
resource "aws_lambda_function" "pay" {}
""") == {
        ("aws_apigatewayv2_api.shop", "sends_to", "aws_apigatewayv2_route.pay"),
        ("aws_apigatewayv2_route.pay", "sends_to", "aws_apigatewayv2_integration.pay"),
        ("aws_apigatewayv2_integration.pay", "sends_to", "aws_lambda_function.pay"),
    }


def test_one_broken_function_does_not_weaken_the_other_routes_of_a_rest_api() -> None:
    text = 'resource "aws_api_gateway_rest_api" "shop" {}\n'
    for name in ("pay", "find"):
        text += f"""
resource "aws_api_gateway_resource" "{name}" {{
  rest_api_id = aws_api_gateway_rest_api.shop.id
  parent_id   = aws_api_gateway_rest_api.shop.root_resource_id
}}
resource "aws_api_gateway_method" "{name}" {{
  rest_api_id = aws_api_gateway_rest_api.shop.id
  resource_id = aws_api_gateway_resource.{name}.id
}}
resource "aws_api_gateway_integration" "{name}" {{
  rest_api_id = aws_api_gateway_rest_api.shop.id
  resource_id = aws_api_gateway_resource.{name}.id
  http_method = aws_api_gateway_method.{name}.http_method
  uri         = aws_lambda_function.{name}.invoke_arn
}}
resource "aws_lambda_function" "{name}" {{}}
"""
    graph = capture_terraform({"main.tf": text})
    result = analyze_failure(graph, Failure(type="node", value="aws_lambda_function.pay"))
    assert {effect.node_id: effect.status for effect in result.affected} == {
        "aws_lambda_function.pay": "failed",
        "aws_api_gateway_integration.pay": "failed",
        "aws_api_gateway_method.pay": "failed",
        "aws_api_gateway_resource.pay": "failed",
        "aws_api_gateway_rest_api.shop": "degraded",
    }
    assert result.unknown == []


def test_a_name_and_a_content_network_send_requests_to_what_is_behind_them() -> None:
    assert kinds("""
resource "aws_route53_zone" "shop" {}
resource "aws_route53_record" "www" {
  zone_id = aws_route53_zone.shop.zone_id
  alias { name = aws_cloudfront_distribution.shop.domain_name }
}
resource "aws_cloudfront_distribution" "shop" {
  origin { domain_name = aws_s3_bucket.pages.bucket_regional_domain_name }
}
resource "aws_s3_bucket" "pages" {}
""") == {
        ("aws_route53_record.www", "placed_in", "aws_route53_zone.shop"),
        ("aws_route53_record.www", "sends_to", "aws_cloudfront_distribution.shop"),
        ("aws_cloudfront_distribution.shop", "sends_to", "aws_s3_bucket.pages"),
    }


def test_the_older_names_of_aws_load_balancers_follow_the_same_rules() -> None:
    assert kinds("""
resource "aws_alb" "front" {}
resource "aws_alb_listener" "https" {
  load_balancer_arn = aws_alb.front.arn
  default_action { target_group_arn = aws_alb_target_group.shop.arn }
}
resource "aws_alb_target_group" "shop" {}
resource "aws_alb_target_group_attachment" "shop" {
  target_group_arn = aws_alb_target_group.shop.arn
  target_id        = aws_instance.shop.id
}
resource "aws_instance" "shop" {}
""") == {
        ("aws_alb.front", "sends_to", "aws_alb_listener.https"),
        ("aws_alb_listener.https", "sends_to", "aws_alb_target_group.shop"),
        ("aws_alb_target_group.shop", "sends_to", "aws_instance.shop"),
    }


def test_events_are_sent_from_the_rule_the_bucket_and_the_topic() -> None:
    assert kinds("""
resource "aws_cloudwatch_event_rule" "night" {}
resource "aws_cloudwatch_event_target" "night" {
  rule = aws_cloudwatch_event_rule.night.name
  arn  = aws_lambda_function.report.arn
}
resource "aws_lambda_function" "report" {}
resource "aws_s3_bucket" "files" {}
resource "aws_s3_bucket_notification" "files" {
  bucket = aws_s3_bucket.files.id
  lambda_function { lambda_function_arn = aws_lambda_function.report.arn }
}
resource "google_pubsub_topic" "paid" {}
resource "google_pubsub_subscription" "paid" {
  topic = google_pubsub_topic.paid.id
  push_config { push_endpoint = google_cloud_run_v2_service.mail.uri }
}
resource "google_cloud_run_v2_service" "mail" {}
""") == {
        ("aws_cloudwatch_event_rule.night", "sends_to", "aws_lambda_function.report"),
        ("aws_s3_bucket.files", "sends_to", "aws_lambda_function.report"),
        ("google_pubsub_topic.paid", "sends_to", "google_pubsub_subscription.paid"),
        ("google_pubsub_subscription.paid", "sends_to", "google_cloud_run_v2_service.mail"),
    }


def test_azure_gateways_send_requests_to_the_apps_behind_them() -> None:
    assert kinds("""
resource "azurerm_application_gateway" "front" {
  backend_address_pool { fqdns = [azurerm_linux_web_app.shop.default_hostname] }
}
resource "azurerm_linux_web_app" "shop" {}
resource "azurerm_api_management" "apis" {}
resource "azurerm_api_management_api" "orders" {
  api_management_name = azurerm_api_management.apis.name
  service_url         = "https://${azurerm_linux_web_app.shop.default_hostname}"
}
""") == {
        ("azurerm_application_gateway.front", "sends_to", "azurerm_linux_web_app.shop"),
        ("azurerm_api_management.apis", "sends_to", "azurerm_api_management_api.orders"),
        ("azurerm_api_management_api.orders", "sends_to", "azurerm_linux_web_app.shop"),
    }


def test_a_broken_reader_does_not_stop_the_shop_that_publishes() -> None:
    graph = capture_terraform(
        {
            "main.tf": """resource "google_pubsub_topic" "paid" {}
resource "google_pubsub_subscription" "paid" {
  topic = google_pubsub_topic.paid.id
  push_config { push_endpoint = google_cloud_run_v2_service.mail.uri }
}
resource "google_cloud_run_v2_service" "mail" {}
resource "google_cloud_run_v2_service" "shop" {
  template { topic = google_pubsub_topic.paid.id }
}
"""
        }
    )
    failure = Failure(type="node", value="google_cloud_run_v2_service.mail")
    result = analyze_failure(graph, failure)
    assert [effect.node_id for effect in result.affected] == ["google_cloud_run_v2_service.mail"]
    assert result.unknown == []


def test_a_very_long_path_is_not_kept_in_memory() -> None:
    before = _rules_for.cache_info().currsize
    found = links(f"""
resource "aws_vpc" "net" {{}}
resource "aws_subnet" "app" {{ {"x" * (MAX_NAME + 1)}vpc_id = aws_vpc.net.id }}
""")
    assert found == {("aws_subnet.app", "unknown", "aws_vpc.net", "observed")}
    assert _rules_for.cache_info().currsize == before


def test_a_dns_record_is_a_route_only_when_its_value_is_an_address() -> None:
    assert kinds("""
resource "aws_ses_domain_identity" "shop" {}
resource "azurerm_linux_web_app" "shop" {}
resource "aws_db_instance" "orders" {}
resource "aws_route53_record" "proof" {
  type    = "TXT"
  records = [
    aws_ses_domain_identity.shop.verification_token,
    azurerm_linux_web_app.shop.custom_domain_verification_id,
  ]
}
resource "aws_route53_record" "db" {
  type    = "CNAME"
  records = [aws_db_instance.orders.address]
}
resource "google_compute_global_address" "shop" {}
resource "google_dns_record_set" "www" {
  type    = "A"
  rrdatas = [google_compute_global_address.shop.address]
}
resource "azurerm_dns_cname_record" "www" {
  record = azurerm_linux_web_app.shop.default_hostname
}
""") == {
        ("aws_route53_record.proof", "unknown", "aws_ses_domain_identity.shop"),
        ("aws_route53_record.proof", "unknown", "azurerm_linux_web_app.shop"),
        ("aws_route53_record.db", "sends_to", "aws_db_instance.orders"),
        ("google_dns_record_set.www", "sends_to", "google_compute_global_address.shop"),
        ("azurerm_dns_cname_record.www", "sends_to", "azurerm_linux_web_app.shop"),
    }


def test_an_api_management_backend_is_not_used_only_because_it_is_registered() -> None:
    assert kinds("""
resource "azurerm_api_management" "apis" {}
resource "azurerm_linux_web_app" "shop" {}
resource "azurerm_api_management_backend" "shop" {
  api_management_name = azurerm_api_management.apis.name
  url                 = azurerm_linux_web_app.shop.default_hostname
}
""") == {
        ("azurerm_api_management_backend.shop", "placed_in", "azurerm_api_management.apis"),
        ("azurerm_api_management_backend.shop", "sends_to", "azurerm_linux_web_app.shop"),
    }


def test_event_grid_topics_send_to_what_their_subscription_names() -> None:
    assert kinds("""
resource "azurerm_eventgrid_system_topic" "files" {}
resource "azurerm_servicebus_queue" "new" {}
resource "azurerm_eventgrid_system_topic_event_subscription" "new" {
  system_topic                  = azurerm_eventgrid_system_topic.files.name
  service_bus_queue_endpoint_id = azurerm_servicebus_queue.new.id
}
""") == {("azurerm_eventgrid_system_topic.files", "sends_to", "azurerm_servicebus_queue.new")}


def test_a_joining_part_with_one_known_side_keeps_an_unknown_link() -> None:
    assert kinds("""
resource "aws_sns_topic" "paid" {}
resource "aws_sns_topic_subscription" "mail" {
  topic_arn = aws_sns_topic.paid.arn
  endpoint  = "orders@example.com"
}
""") == {("aws_sns_topic_subscription.mail", "unknown", "aws_sns_topic.paid")}
    assert kinds("""
locals { topic = var.topic_arn }
resource "aws_lambda_function" "mail" {}
resource "aws_sns_topic_subscription" "mail" {
  topic_arn = local.topic
  endpoint  = aws_lambda_function.mail.arn
}
""") == {("aws_sns_topic_subscription.mail", "unknown", "aws_lambda_function.mail")}


def test_a_scheduler_keeps_nothing_so_its_job_fails_with_its_only_target() -> None:
    graph = capture_terraform(
        {
            "main.tf": """resource "google_cloud_scheduler_job" "night" {
  http_target { uri = google_cloud_run_v2_service.report.uri }
}
resource "google_cloud_run_v2_service" "report" {}
"""
        }
    )
    failure = Failure(type="node", value="google_cloud_run_v2_service.report")
    affected = analyze_failure(graph, failure).affected
    assert {effect.node_id: effect.status for effect in affected} == {
        "google_cloud_run_v2_service.report": "failed",
        "google_cloud_scheduler_job.night": "failed",
    }
