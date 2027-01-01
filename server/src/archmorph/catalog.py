from datetime import date
from pathlib import Path
from typing import Annotated, Literal, Self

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
    sources: list[AnyHttpUrl] = Field(
        default_factory=list, description="The vendor pages that the differences come from."
    )

    @field_validator("differences")
    @classmethod
    def differences_must_not_be_blank(cls, value: list[str]) -> list[str]:
        if any(not difference.strip() for difference in value):
            raise ValueError("differences must not be blank")
        return value


class ServiceSet(CatalogModel):
    """The same thing in each cloud, and how each two of them differ."""

    services: dict[Cloud, Service]
    comparisons: list[Comparison]

    @model_validator(mode="after")
    def validate_coverage(self) -> Self:
        if set(self.services) != {"aws", "azure", "gcp"}:
            raise ValueError("services must cover all three clouds")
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


class Capability(ServiceSet):
    name: CapabilityName


class EngineProduct(CatalogModel):
    name: str = Field(min_length=1)
    terraform_type: str = Field(min_length=1)


class DatabaseEngine(CatalogModel):
    """An engine that a general database type, such as ``aws_db_instance``, can run."""

    id: str = Field(pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1)
    written_as: list[Annotated[str, Field(pattern=r"^[a-z0-9_-]+\*?$")]] = Field(
        default_factory=list,
        description="Other values in the file, in lower case. A star at the end matches any text.",
    )
    products: dict[Cloud, EngineProduct]
    moves_as: Literal["postgres", "mysql"] | None = Field(
        description="The engine to use in another cloud. Null when there is no match yet."
    )
    difference: str | None = Field(default=None, min_length=1)
    source: AnyHttpUrl | None = None


class Databases(CatalogModel):
    unknown_engine: str = Field(min_length=1)
    products: dict[Cloud, str] = Field(
        description="The name of the product when its engine is not in this list."
    )
    engines: list[DatabaseEngine]
    mysql: ServiceSet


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


class Helper(CatalogModel):
    """Types that are only a piece of another part, so they need no match of their own."""

    note: str = Field(min_length=1)
    terraform_types: list[str] = Field(min_length=1)


class OwnType(CatalogModel):
    """A part that no cloud provider has a type for, such as a system in a company's building."""

    terraform_type: str = Field(pattern=r"^archmorph_[a-z_]+$")
    name: str = Field(min_length=1)
    kind: Literal["runs", "data", "messages", "connects", "protects", "other"]
    for_design: bool = Field(description="True when a new design may use it.")
    when_moved: str = Field(min_length=1)
    products: dict[Cloud, str] = Field(
        default_factory=dict, description="What a cloud calls it, when it has a name there."
    )


class Catalog(CatalogModel):
    last_verified: date
    capabilities: list[Capability]
    helpers: list[Helper]
    own_types: list[OwnType]
    databases: Databases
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
        helpers = [item for helper in self.helpers for item in helper.terraform_types]
        matched = {
            item
            for capability in self.capabilities
            for service in capability.services.values()
            for item in (service.terraform_type, *service.other_types)
        }
        if len(helpers) != len(set(helpers)) or matched & set(helpers):
            raise ValueError("a type is a helper once, and has no match of its own")
        return self


catalog = Catalog.model_validate_json(Path(__file__).with_name("catalog.json").read_text())


_HELPERS = {item: helper.note for helper in catalog.helpers for item in helper.terraform_types} | {
    own.terraform_type: own.when_moved for own in catalog.own_types
}


def helper_note(terraform_type: str) -> str | None:
    """Say which part a helper goes with, or return None for a part of its own."""
    return _HELPERS.get(terraform_type)


_DATABASE = next(item for item in catalog.capabilities if item.name == "postgresql_database")


def resolve_terraform_type(terraform_type: str) -> tuple[Capability, Cloud] | None:
    for capability in catalog.capabilities:
        for cloud, service in capability.services.items():
            if terraform_type == service.terraform_type or terraform_type in service.other_types:
                return capability, cloud
    # A MySQL server is the same kind of part as a PostgreSQL server.
    for cloud, service in catalog.databases.mysql.services.items():
        if terraform_type == service.terraform_type:
            return _DATABASE, cloud
    return None


def lookup_terraform_type(terraform_type: str) -> Capability | None:
    match = resolve_terraform_type(terraform_type)
    return match[0] if match else None


def find_engine(written: str) -> DatabaseEngine | None:
    """Return the engine for a value such as ``aurora-mysql`` or ``MYSQL_8_0``."""
    value = written.lower()
    for engine in catalog.databases.engines:
        for pattern in (engine.id, *engine.written_as):
            if value == pattern or (pattern.endswith("*") and value.startswith(pattern[:-1])):
                return engine
    return None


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
        "azurerm_storage_account",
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
