from datetime import date
from pathlib import Path
from typing import Literal, Self

from fastapi import APIRouter
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator, model_validator

Cloud = Literal["aws", "azure", "gcp"]
TERRAFORM_PREFIXES: dict[Cloud, str] = {"aws": "aws_", "azure": "azurerm_", "gcp": "google_"}
CapabilityName = Literal[
    "virtual_machine",
    "serverless_container",
    "managed_kubernetes",
    "function",
    "object_storage",
    "block_storage",
    "file_storage",
    "postgresql_database",
    "key_value_database",
    "in_memory_cache",
    "queue",
    "publish_subscribe_topic",
    "event_stream",
    "load_balancer",
    "cdn",
    "secret_store",
    "virtual_network",
    "subnet",
    "network_firewall",
    "nat_gateway",
    "dns_zone",
    "container_registry",
    "workload_identity",
    "encryption_key",
    "log_store",
    "api_gateway",
    "data_warehouse",
]
SENSITIVE_CAPABILITIES: frozenset[CapabilityName] = frozenset(
    {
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
        "encryption_key",
        "workload_identity",
        "log_store",
        "data_warehouse",
    }
)


class CatalogModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Scaling(CatalogModel):
    mode: Literal["automatic", "configured", "fixed", "not_applicable", "unknown"]
    note: str = Field(min_length=1)


class Service(CatalogModel):
    name: str = Field(min_length=1)
    terraform_type: str = Field(min_length=1)
    documentation: AnyHttpUrl
    other_types: list[str] = Field(default_factory=list)
    scaling: Scaling

    @field_validator("other_types")
    @classmethod
    def other_types_must_not_be_blank(cls, value: list[str]) -> list[str]:
        if any(not terraform_type.strip() for terraform_type in value):
            raise ValueError("other Terraform types must not be blank")
        return value

    @field_validator("documentation")
    @classmethod
    def documentation_must_use_https(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.scheme != "https":
            raise ValueError("documentation must use HTTPS")
        return value


class Comparison(CatalogModel):
    clouds: tuple[Cloud, Cloud]
    verdict: Literal["equivalent", "works_with_changes"]
    differences: list[str] = Field(min_length=1)

    @field_validator("differences")
    @classmethod
    def differences_must_not_be_blank(cls, value: list[str]) -> list[str]:
        if any(not difference.strip() for difference in value):
            raise ValueError("differences must not be blank")
        return value


class Capability(CatalogModel):
    name: CapabilityName
    services: dict[Cloud, Service]
    comparisons: list[Comparison]

    @model_validator(mode="after")
    def validate_coverage(self) -> Self:
        if set(self.services) != {"aws", "azure", "gcp"}:
            raise ValueError("each capability must cover all three clouds")
        for cloud, service in self.services.items():
            if not service.terraform_type.startswith(TERRAFORM_PREFIXES[cloud]):
                raise ValueError(f"Terraform type does not match cloud: {cloud}")
            for terraform_type in service.other_types:
                if not terraform_type.startswith(TERRAFORM_PREFIXES[cloud]):
                    raise ValueError(f"Other Terraform type does not match cloud: {cloud}")
        pairs = [frozenset(comparison.clouds) for comparison in self.comparisons]
        if len(pairs) != 3 or set(pairs) != {
            frozenset(("aws", "azure")),
            frozenset(("aws", "gcp")),
            frozenset(("azure", "gcp")),
        }:
            raise ValueError("each cloud pair must be compared exactly once")
        return self


class Product(CatalogModel):
    """A product that is shown with its name and icon, but has no match in the other clouds yet."""

    name: str = Field(min_length=1)
    cloud: Cloud
    kind: Literal["runs", "data", "messages", "connects", "protects", "other"]
    icon: str = Field(pattern=r"^[a-z0-9_]+$")
    terraform_types: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_types(self) -> Self:
        prefix = TERRAFORM_PREFIXES[self.cloud]
        if any(not terraform_type.startswith(prefix) for terraform_type in self.terraform_types):
            raise ValueError(f"Terraform type does not match cloud: {self.cloud}")
        return self


class Catalog(CatalogModel):
    last_verified: date
    capabilities: list[Capability]
    products: list[Product]

    @model_validator(mode="after")
    def validate_catalog(self) -> Self:
        names = [capability.name for capability in self.capabilities]
        if len(names) != 27 or len(set(names)) != 27:
            raise ValueError("catalog must contain each of the 27 capabilities once")
        types = []
        for capability in self.capabilities:
            for service in capability.services.values():
                types.append(service.terraform_type)
                types.extend(service.other_types)
        for product in self.products:
            types.extend(product.terraform_types)
        if len(types) != len(set(types)):
            raise ValueError("Terraform types must be unique")
        return self


catalog = Catalog.model_validate_json(Path(__file__).with_name("catalog.json").read_text())


def resolve_terraform_type(terraform_type: str) -> tuple[Capability, Cloud] | None:
    for capability in catalog.capabilities:
        for cloud, service in capability.services.items():
            if terraform_type == service.terraform_type or terraform_type in service.other_types:
                return capability, cloud
    return None


def lookup_terraform_type(terraform_type: str) -> Capability | None:
    match = resolve_terraform_type(terraform_type)
    return match[0] if match else None


router = APIRouter()


KEEPS: frozenset[CapabilityName] = frozenset(
    {"queue", "publish_subscribe_topic", "event_stream", "object_storage", "file_storage"}
)

# Products without a capability that also hold messages, or try again until they arrive.
# A scheduler or a live connection, such as SignalR, holds nothing and is left out.
KEEPING_TYPES = frozenset(
    {
        "aws_cloudwatch_event_bus",
        "aws_cloudwatch_event_rule",
        "aws_kinesis_firehose_delivery_stream",
        "aws_mq_broker",
        "aws_msk_cluster",
        "aws_msk_serverless_cluster",
        "azurerm_eventgrid_system_topic",
        "azurerm_eventgrid_topic",
        "azurerm_eventhub_namespace",
        "azurerm_servicebus_namespace",
        "azurerm_servicebus_subscription",
        "azurerm_storage_queue",
        "google_eventarc_trigger",
        "google_pubsub_subscription",
    }
)


def keeps_what_it_gets(terraform_type: str) -> bool:
    """True for a part that stores messages or files, whoever reads them and whenever."""
    capability = lookup_terraform_type(terraform_type)
    if capability is not None:
        return capability.name in KEEPS
    return terraform_type in KEEPING_TYPES


@router.get("/api/catalog")
def get_catalog() -> Catalog:
    return catalog
