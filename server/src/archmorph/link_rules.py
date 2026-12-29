"""What a reference in Terraform means. The rules are in "What a link means" in the architecture.

Each row reads: a ``source`` resource that refers to a ``target`` resource in the attribute
``path`` is linked with ``kind``. Nested blocks are joined with dots, as in
``default_action.target_group_arn``. ``*`` in a type or path matches any text. ``turned``
means that Terraform points against the request, so the link goes from target to source.

``via`` is set for a part that only joins two others, such as an attachment: the link then goes
from the part named in ``via`` to the part named in ``path``, and the joining part has no links
of its own, unless one of the two is not in the files. ``alone`` keeps a link only when no other
link sends requests to its target, such as an address pool without a rule, which hangs directly
under its load balancer.
"""

from fnmatch import fnmatchcase
from functools import lru_cache
from typing import NamedTuple

from archmorph.catalog import catalog, lookup_terraform_type
from archmorph.graph import LinkKind

_DNS_VALUES = {"aws_route53_record": "records", "google_dns_record_set": "rrdatas"}


class Rule(NamedTuple):
    source: str
    path: str
    target: str
    kind: LinkKind
    turned: bool = False
    via: str = ""
    alone: bool = False


MAX_NAME = 256
# Put before the path of a DNS value that is an address. Other DNS values, such as a code that
# proves who owns a domain, are not a route.
ADDRESS = "address of "
S: LinkKind = "sends_to"
P: LinkKind = "placed_in"

RULES: tuple[Rule, ...] = (
    # AWS load balancer: load balancer, listener, listener rule, target group, then what runs
    Rule("aws_lb_listener", "load_balancer_arn", "aws_lb", S, turned=True),
    Rule("aws_lb_listener", "default_action.target_group_arn", "aws_lb_target_group", S),
    Rule("aws_lb_listener", "default_action.forward.target_group.arn", "aws_lb_target_group", S),
    Rule("aws_lb_listener_rule", "listener_arn", "aws_lb_listener", S, turned=True),
    Rule("aws_lb_listener_rule", "action.target_group_arn", "aws_lb_target_group", S),
    Rule("aws_lb_listener_rule", "action.forward.target_group.arn", "aws_lb_target_group", S),
    Rule(
        "aws_ecs_service", "load_balancer.target_group_arn", "aws_lb_target_group", S, turned=True
    ),
    Rule("aws_autoscaling_group", "target_group_arns", "aws_lb_target_group", S, turned=True),
    Rule("aws_lb_target_group_attachment", "target_id", "*", S, via="target_group_arn"),
    Rule(
        "aws_autoscaling_attachment",
        "autoscaling_group_name",
        "aws_autoscaling_group",
        S,
        via="lb_target_group_arn",
    ),
    Rule(
        "aws_autoscaling_attachment",
        "autoscaling_group_name",
        "aws_autoscaling_group",
        S,
        via="elb",
    ),
    Rule("aws_sns_topic_subscription", "endpoint", "*", S, via="topic_arn"),
    Rule("aws_ecs_service", "task_definition", "aws_ecs_task_definition", "needs"),
    Rule("aws_lambda_event_source_mapping", "function_name", "aws_lambda_function", "needs"),
    Rule("aws_lambda_event_source_mapping", "event_source_arn", "*", "needs"),
    Rule("aws_elb", "instances", "aws_instance", S),
    Rule("aws_autoscaling_group", "load_balancers", "aws_elb", S, turned=True),
    # Amazon API Gateway: API, route, integration, then what runs
    Rule("aws_apigatewayv2_route", "api_id", "aws_apigatewayv2_api", S, turned=True),
    Rule("aws_apigatewayv2_route", "target", "aws_apigatewayv2_integration", S),
    Rule(
        "aws_apigatewayv2_integration",
        "api_id",
        "aws_apigatewayv2_api",
        S,
        turned=True,
        alone=True,
    ),
    Rule("aws_apigatewayv2_integration", "integration_uri", "*", S),
    # The older REST kind: API, resource, method, integration, then what runs
    Rule("aws_api_gateway_resource", "parent_id", "aws_api_gateway_*", S, turned=True),
    Rule("aws_api_gateway_method", "resource_id", "aws_api_gateway_*", S, turned=True),
    Rule("aws_api_gateway_integration", "http_method", "aws_api_gateway_method", S, turned=True),
    Rule(
        "aws_api_gateway_integration",
        "resource_id",
        "aws_api_gateway_*",
        S,
        turned=True,
        alone=True,
    ),
    Rule("aws_api_gateway_integration", "uri", "*", S),
    Rule(
        "aws_api_gateway_method",
        "rest_api_id",
        "aws_api_gateway_rest_api",
        S,
        turned=True,
        alone=True,
    ),
    Rule(
        "aws_api_gateway_integration",
        "rest_api_id",
        "aws_api_gateway_rest_api",
        S,
        turned=True,
        alone=True,
    ),
    # Amazon CloudFront, DNS and events
    Rule("aws_cloudfront_distribution", "origin.domain_name", "*", S),
    Rule("aws_route53_record", "alias.name", "*", S),
    Rule("aws_route53_record", ADDRESS + "records", "*", S),
    Rule("aws_route53_record", "zone_id", "aws_route53_zone", P),
    Rule("aws_cloudwatch_event_target", "arn", "*", S, via="rule"),
    Rule("aws_s3_bucket_notification", "lambda_function.lambda_function_arn", "*", S, via="bucket"),
    Rule("aws_s3_bucket_notification", "queue.queue_arn", "*", S, via="bucket"),
    Rule("aws_s3_bucket_notification", "topic.topic_arn", "*", S, via="bucket"),
    # Azure load balancer: load balancer, rule, address pool, network interface, machine
    Rule("azurerm_lb_rule", "loadbalancer_id", "azurerm_lb", S, turned=True),
    Rule("azurerm_lb_rule", "backend_address_pool_ids", "azurerm_lb_backend_address_pool", S),
    Rule(
        "azurerm_lb_backend_address_pool",
        "loadbalancer_id",
        "azurerm_lb",
        S,
        turned=True,
        alone=True,
    ),
    Rule(
        "azurerm_network_interface_backend_address_pool_association",
        "network_interface_id",
        "azurerm_network_interface",
        S,
        via="backend_address_pool_id",
    ),
    Rule(
        "azurerm_*virtual_machine",
        "network_interface_ids",
        "azurerm_network_interface",
        S,
        turned=True,
    ),
    Rule(
        "azurerm_*virtual_machine_scale_set",
        "network_interface.ip_configuration.load_balancer_backend_address_pool_ids",
        "azurerm_lb_backend_address_pool",
        S,
        turned=True,
    ),
    # Azure Front Door: endpoint, route, origin group, origin, then what it sends to
    Rule(
        "azurerm_cdn_frontdoor_route",
        "cdn_frontdoor_endpoint_id",
        "azurerm_cdn_frontdoor_endpoint",
        S,
        turned=True,
    ),
    Rule(
        "azurerm_cdn_frontdoor_route",
        "cdn_frontdoor_origin_group_id",
        "azurerm_cdn_frontdoor_origin_group",
        S,
    ),
    Rule(
        "azurerm_cdn_frontdoor_origin",
        "cdn_frontdoor_origin_group_id",
        "azurerm_cdn_frontdoor_origin_group",
        S,
        turned=True,
    ),
    Rule("azurerm_cdn_frontdoor_origin", "host_name", "*", S),
    Rule("azurerm_cdn_frontdoor_*", "cdn_frontdoor_profile_id", "azurerm_cdn_frontdoor_profile", P),
    # Azure Application Gateway, API Management, Traffic Manager, DNS and events
    Rule("azurerm_application_gateway", "backend_address_pool.fqdns", "*", S),
    Rule(
        "azurerm_network_interface_application_gateway_backend_address_pool_association",
        "network_interface_id",
        "azurerm_network_interface",
        S,
        via="backend_address_pool_id",
    ),
    Rule(
        "azurerm_*virtual_machine_scale_set",
        "network_interface.ip_configuration.application_gateway_backend_address_pool_ids",
        "azurerm_application_gateway",
        S,
        turned=True,
    ),
    Rule(
        "azurerm_api_management_api",
        "api_management_name",
        "azurerm_api_management",
        S,
        turned=True,
    ),
    Rule("azurerm_api_management_api", "service_url", "*", S),
    Rule(
        "azurerm_api_management_backend",
        "api_management_name",
        "azurerm_api_management",
        P,
    ),
    Rule("azurerm_api_management_backend", "url", "*", S),
    Rule("azurerm_traffic_manager_azure_endpoint", "target_resource_id", "*", S, via="profile_id"),
    Rule("azurerm_*dns_a_record", "records", "*", S),
    Rule("azurerm_*dns_aaaa_record", "records", "*", S),
    Rule("azurerm_*dns_cname_record", "record", "*", S),
    Rule("azurerm_dns_*_record", "target_resource_id", "*", S),
    Rule("azurerm_*dns_*_record", "*zone_name", "azurerm_*dns_zone", P),
    Rule("azurerm_eventgrid_event_subscription", "*endpoint*", "*", S, via="scope"),
    Rule(
        "azurerm_eventgrid_system_topic_event_subscription",
        "*endpoint*",
        "*",
        S,
        via="system_topic",
    ),
    # Google Cloud: forwarding rule, proxy, URL map, backend service, group, then what runs
    Rule("google_compute_*forwarding_rule", "target", "google_compute_*target_*", S),
    Rule(
        "google_compute_*forwarding_rule", "backend_service", "google_compute_*backend_service", S
    ),
    Rule("google_compute_*target_*", "url_map", "google_compute_*url_map", S),
    Rule("google_compute_*target_*", "backend_service", "google_compute_*backend_service", S),
    Rule("google_compute_*url_map", "default_service", "google_compute_*backend_*", S),
    Rule("google_compute_*url_map", "path_matcher.default_service", "google_compute_*backend_*", S),
    Rule(
        "google_compute_*url_map", "path_matcher.path_rule.service", "google_compute_*backend_*", S
    ),
    Rule(
        "google_compute_*url_map",
        "path_matcher.route_rules.service",
        "google_compute_*backend_*",
        S,
    ),
    Rule(
        "google_compute_*url_map",
        "*weighted_backend_services.backend_service",
        "google_compute_*backend_service",
        S,
    ),
    Rule("google_compute_*backend_service", "backend.group", "*", S),
    Rule("google_compute_*network_endpoint_group", "cloud_run.service", "google_cloud_run*", S),
    Rule(
        "google_compute_*network_endpoint_group",
        "cloud_function.function",
        "google_cloudfunctions*",
        S,
    ),
    Rule("google_compute_instance_group", "instances", "google_compute_instance", S),
    Rule("google_compute_backend_bucket", "bucket_name", "google_storage_bucket", S),
    Rule("google_compute_target_pool", "instances", "google_compute_instance", S),
    # Google Cloud DNS and events
    Rule("google_dns_record_set", ADDRESS + "rrdatas", "*", S),
    Rule("google_dns_record_set", "managed_zone", "google_dns_managed_zone", P),
    Rule("google_pubsub_subscription", "topic", "google_pubsub_topic", S, turned=True),
    Rule("google_pubsub_subscription", "push_config.push_endpoint", "*", S),
    Rule(
        "google_eventarc_trigger", "transport.pubsub.topic", "google_pubsub_topic", S, turned=True
    ),
    Rule("google_eventarc_trigger", "destination.cloud_run_service.service", "*", S),
    Rule("google_cloud_scheduler_job", "http_target.uri", "*", S),
    Rule("google_cloud_scheduler_job", "pubsub_target.topic_name", "google_pubsub_topic", S),
    # Placement: networks, subnets, resource groups, clusters, namespaces and servers
    Rule("*", "vpc_id", "aws_vpc", P),
    Rule("*", "*subnet_id", "aws_subnet", P),
    Rule("*", "*subnet_ids", "aws_subnet", P),
    Rule("*", "*subnets", "aws_subnet", P),
    Rule("aws_autoscaling_group", "vpc_zone_identifier", "aws_subnet", P),
    Rule("*", "db_subnet_group_name", "aws_db_subnet_group", P),
    Rule("aws_eks_node_group", "cluster_name", "aws_eks_cluster", P),
    Rule("aws_ecs_service", "cluster", "aws_ecs_cluster", P),
    Rule("aws_rds_cluster_instance", "cluster_identifier", "aws_rds_cluster", P),
    Rule("*", "resource_group_name", "azurerm_resource_group", P),
    Rule("*", "virtual_network_name", "azurerm_virtual_network", P),
    Rule("*", "*subnet_id", "azurerm_subnet", P),
    Rule(
        "azurerm_kubernetes_cluster_node_pool",
        "kubernetes_cluster_id",
        "azurerm_kubernetes_cluster",
        P,
    ),
    Rule("azurerm_key_vault_*", "key_vault_id", "azurerm_key_vault", P),
    Rule("*", "namespace_id", "azurerm_*namespace", P),
    Rule("*", "namespace_name", "azurerm_*namespace", P),
    Rule("*", "topic_id", "azurerm_servicebus_topic", P),
    Rule("*", "server_id", "azurerm_*server", P),
    Rule("*", "server_name", "azurerm_*server", P),
    Rule("*", "container_app_environment_id", "azurerm_container_app_environment", P),
    Rule("*", "*network", "google_compute_network", P),
    Rule("*", "*subnetwork", "google_compute_subnetwork", P),
    Rule("google_container_node_pool", "cluster", "google_container_cluster", P),
    Rule("google_sql_database", "instance", "google_sql_database_instance", P),
)

# A part that runs something needs the data, messages, secrets and other running parts it names.
_RUNS = frozenset({"virtual_machine", "serverless_container", "managed_kubernetes", "function"})
_NEEDED = _RUNS | {
    "object_storage",
    "block_storage",
    "file_storage",
    "postgresql_database",
    "key_value_database",
    "in_memory_cache",
    "queue",
    "publish_subscribe_topic",
    "event_stream",
    "secret_store",
    "data_warehouse",
}
_PRODUCTS = {
    terraform_type: product
    for product in catalog.products
    for terraform_type in product.terraform_types
}


# Identity and permissions have no kind yet, so a link to them stays as in a design without kind.
_IDENTITY = ("aws_iam_*", "*_iam_*", "azurerm_role_*", "google_service_account*")


@lru_cache(maxsize=4096)
def _role(kind: str) -> str:
    capability = lookup_terraform_type(kind)
    if (capability is not None and capability.name == "workload_identity") or any(
        fnmatchcase(kind, pattern) for pattern in _IDENTITY
    ):
        return "identity"
    if capability is not None:
        if capability.name in _RUNS:
            return "runs"
        return "needed" if capability.name in _NEEDED else ""
    product = _PRODUCTS.get(kind)
    if product is None:
        return ""
    if product.kind == "runs":
        return "runs"
    # A product's icon names its capability, such as ``secret_store`` for a secret version.
    return "needed" if product.kind in ("data", "messages") or product.icon in _NEEDED else ""


def infer_needs(source: str, target: str) -> bool:
    """True when a part that runs something refers to a part it most likely cannot work without.

    A link to an identity or permission is also ``needs``, marked as inferred, as before.
    """
    return _role(target) == "identity" or (
        _role(source) == "runs" and _role(target) in ("runs", "needed")
    )


def rule_path(source: str, path: str, record_type: object) -> str:
    """Mark a DNS value as an address when the type of its record says so."""
    is_address = isinstance(record_type, str) and record_type.upper() in ("A", "AAAA", "CNAME")
    return ADDRESS + path if is_address and _DNS_VALUES.get(source) == path else path


def _current_name(kind: str) -> str:
    """Terraform still accepts the older names of the AWS load balancer types."""
    return "aws_lb" + kind.removeprefix("aws_alb") if kind.startswith("aws_alb") else kind


@lru_cache(maxsize=4096)
def _rules_for(source: str, path: str) -> tuple[Rule, ...]:
    source = _current_name(source)
    return tuple(
        rule for rule in RULES if fnmatchcase(source, rule.source) and fnmatchcase(path, rule.path)
    )


def rules(source: str, path: str, target: str) -> list[Rule]:
    """Return every rule for a reference from ``source`` to ``target`` in ``path``."""
    if len(source) > MAX_NAME or len(path) > MAX_NAME:
        return []  # No real name is this long, and the cache would keep it.
    target = _current_name(target)
    return [rule for rule in _rules_for(source, path) if fnmatchcase(target, rule.target)]


@lru_cache(maxsize=4096)
def joins(source: str) -> bool:
    """True when the type only joins two other parts and has no links of its own."""
    source = _current_name(source)
    return any(rule.via and fnmatchcase(source, rule.source) for rule in RULES)
