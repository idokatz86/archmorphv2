import hashlib
import json
import re
from collections import deque
from collections.abc import Collection, Mapping
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

Provider = Literal["aws", "azure", "gcp", "other"]

_GCP_LOCATION = re.compile(r"(?P<region>[a-z]+-[a-z]+[0-9]+)(?P<zone>-[a-z])?")
_AWS_LOCATION = re.compile(r"(?P<region>[a-z]{2}(?:-[a-z]+)+-[0-9]+)(?P<zone>[a-z])?")


# The limits of a design. They apply to every way a design arrives: REST, MCP, A2A and capture.
MAX_NODES = 2_000
MAX_CONNECTIONS = 5_000
MAX_ID_LENGTH = 256  # bytes as written in JSON
MAX_NAME_LENGTH = 200
MAX_LABEL_LENGTH = 100  # kind, region and zone names
MAX_SOURCE_LENGTH = 500
MAX_ZONES = 10
MAX_SETTINGS = 200
# Answers show at most this many parts of a path: the first and the last halves.
MAX_PATH_LENGTH = 20

LIMIT_ERROR = "design_limit"


def _limit(subject: str, limit: int, unit: str, count: int) -> PydanticCustomError:
    return PydanticCustomError(
        LIMIT_ERROR,
        "{subject} can have at most {limit} {unit}; this one has {count}",
        {"subject": subject, "limit": f"{limit:,}", "unit": unit, "count": f"{count:,}"},
    )


def limit_message(exc: ValidationError) -> str | None:
    """Return the sentence of the first design limit that was exceeded, if any."""
    for error in exc.errors(include_url=False):
        if error["type"] == LIMIT_ERROR:
            return error["msg"]
    return None


def parent_path(node_id: str, parents: Mapping[str, str | None]) -> tuple[list[str], bool]:
    """Return the path from the root to a node and whether it was shortened.

    A path longer than ``MAX_PATH_LENGTH`` keeps only its first and last parts,
    so an answer stays small for a long chain.
    """
    path = []
    current: str | None = node_id
    while current is not None:
        path.append(current)
        current = parents[current]
    path.reverse()
    if len(path) <= MAX_PATH_LENGTH:
        return path, False
    half = MAX_PATH_LENGTH // 2
    return [*path[:half], *path[-half:]], True


def path_shortened_field() -> Any:
    """A flag that appears in an answer only when a path was shortened."""
    return Field(
        default=False,
        exclude_if=lambda shortened: not shortened,
        description=f"True when the path had more than {MAX_PATH_LENGTH} parts and only "
        f"the first and last {MAX_PATH_LENGTH // 2} are shown.",
    )


def _length(limit: int, subject: str | None = None) -> AfterValidator:
    def check(value: str, info: ValidationInfo) -> str:
        if len(value) > limit:
            raise _limit(subject or f"The {info.field_name} field", limit, "characters", len(value))
        return value

    return AfterValidator(check)


def _json_size(value: str) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8", "surrogatepass")) - 2


def _id_size(value: str, info: ValidationInfo) -> str:
    # Answers repeat IDs many times, so an ID is measured in bytes as written in JSON.
    size = _json_size(value)
    if size > MAX_ID_LENGTH:
        raise _limit(f"The {info.field_name} field", MAX_ID_LENGTH, "bytes", size)
    return value


Id = Annotated[str, AfterValidator(_id_size)]
Name = Annotated[str, _length(MAX_NAME_LENGTH)]
Label = Annotated[str, _length(MAX_LABEL_LENGTH)]
Zone = Annotated[str, _length(MAX_LABEL_LENGTH, "A zone name")]
Source = Annotated[str, _length(MAX_SOURCE_LENGTH)]


def link_id(plain: str) -> str:
    """Return a generated ID, or a short stable one with a hash when it would be too long."""
    if _json_size(plain) <= MAX_ID_LENGTH:
        return plain
    prefix = ""
    for char in plain:
        if _json_size(prefix + char) > 64:
            break
        prefix += char
    digest = hashlib.sha256(plain.encode("utf-8", "surrogatepass")).hexdigest()[:16]
    return f"{prefix}~{digest}"


def location_key(location: str) -> str:
    """Return the common form of a location, used only to compare locations."""
    return "".join(location.split()).lower()


def region_of(provider: Provider, location: str) -> str | None:
    """Return the common form of the region that contains a region or zone.

    A Google Cloud location that is not a region or zone, such as the
    multi-region ``EU``, returns ``None`` because it is unknown. Other
    locations that are not a known zone form are their own region.
    """
    key = location_key(location)
    if provider == "gcp":
        match = _GCP_LOCATION.fullmatch(key)
        return match.group("region") if match else None
    if provider == "aws" and (match := _AWS_LOCATION.fullmatch(key)):
        return match.group("region")
    return key or None


class _GraphModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(_GraphModel):
    source: Source
    status: Literal["observed", "inferred", "stated", "proposed"] = Field(
        description="Observed was read, inferred was worked out, stated comes from a person, and "
        "proposed was designed by the app and does not exist yet."
    )

    @field_validator("source")
    @classmethod
    def source_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("evidence source must not be blank")
        return value


# The only settings a design keeps: the ones that matter for a decision. Nothing else is read,
# so no secret can be stored.
SettingName = Literal[
    "inbound_rule",
    "public_access",
    "encryption",
    "deletion_protection",
    "backup_retention_days",
    "multi_zone",
    "engine",
    "engine_version",
    "size",
    "copies",
]


class Setting(_GraphModel):
    name: SettingName
    value: StrictBool | StrictInt | Label | None = Field(
        description="The value as written, or null when it is not known, such as a variable. "
        "For an inbound rule, the address range it is open to."
    )
    ports: Label | None = Field(
        default=None,
        description="Inbound rules only: a port such as 22, a range such as 80-443, or all. "
        "Null when it is not known.",
    )
    source: Source

    @field_validator("source")
    @classmethod
    def source_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("setting source must not be blank")
        return value

    @model_validator(mode="after")
    def ports_only_for_rules(self) -> Self:
        if self.name == "inbound_rule":
            if isinstance(self.value, bool | int):
                raise ValueError("an inbound rule's value is an address range")
        elif self.ports is not None:
            raise ValueError("only an inbound rule has ports")
        return self


MarkName = Literal["sensitive", "open_to_outsiders", "way_out"]


class Mark(_GraphModel):
    """A fact about what a part holds or does: it holds sensitive data, takes in text from
    outsiders, or can send something away. A part without a mark may still be any of them."""

    name: MarkName
    evidence: Evidence


# The only marks guessed from the type of a part. Only clear cases; every other part has none.
GUESSED_MARKS: dict[str, tuple[MarkName, ...]] = {
    "aws_secretsmanager_secret": ("sensitive",),
    "azurerm_key_vault": ("sensitive",),
    "google_secret_manager_secret": ("sensitive",),
    "aws_ses_domain_identity": ("way_out",),
    "aws_sesv2_email_identity": ("way_out",),
    "azurerm_communication_service": ("way_out",),
    "azurerm_email_communication_service": ("way_out",),
}


def guessed_marks(kind: str) -> list[Mark]:
    """Return the marks that the fixed table gives a part of this type."""
    return [
        Mark(
            name=name,
            evidence=Evidence(source=f"Guessed from the type {kind}.", status="inferred"),
        )
        for name in GUESSED_MARKS.get(kind, ())
    ]


class Node(_GraphModel):
    id: Id
    name: Name
    kind: Label
    provider: Provider
    region: Label | None = None
    zones: list[Zone] = Field(default_factory=list)
    area: Label | None = Field(
        default=None,
        exclude_if=lambda area: area is None,
        description="The group in which people look for the part, such as Agent platform. It has "
        "no effect on any test.",
    )
    settings: list[Setting] | None = Field(
        default=None,
        exclude_if=lambda settings: settings is None,
        description="Left out when the part's settings were not read. An empty list means that "
        "they were read and there are none, such as a firewall that is open to nobody.",
    )
    marks: list[Mark] = Field(
        default_factory=list,
        exclude_if=lambda marks: not marks,
        description="Sensitive, open to outsiders or a way out. Each at most once. No mark "
        "never means that a part is not one of them.",
    )
    evidence: Evidence

    @field_validator("marks")
    @classmethod
    def one_of_each_mark(cls, value: list[Mark]) -> list[Mark]:
        if len({mark.name for mark in value}) != len(value):
            raise ValueError("a part can have each mark only once")
        return value

    @field_validator("settings", mode="before")
    @classmethod
    def settings_within_limit(cls, value: Any) -> Any:
        if isinstance(value, list) and len(value) > MAX_SETTINGS:
            raise _limit("A part", MAX_SETTINGS, "settings", len(value))
        return value

    @model_validator(mode="after")
    def one_value_per_setting(self) -> Self:
        names = [item.name for item in self.settings or [] if item.name != "inbound_rule"]
        if len(names) != len(set(names)):
            raise ValueError("a part can have each setting only once, except inbound rules")
        return self

    @field_validator("zones", mode="before")
    @classmethod
    def zones_within_limit(cls, value: Any) -> Any:
        if isinstance(value, list) and len(value) > MAX_ZONES:
            raise _limit("A part", MAX_ZONES, "zones", len(value))
        return value

    @field_validator("zones")
    @classmethod
    def zones_must_not_be_blank(cls, value: list[str]) -> list[str]:
        if any(not zone.strip() for zone in value):
            raise ValueError("zone names must not be blank")
        return value


LinkKind = Literal["needs", "sends_to", "placed_in", "unknown"]
RightName = Literal["read", "write", "send"]


class Right(_GraphModel):
    """What the source may do to the target, such as read, as a permission gives it."""

    name: RightName
    evidence: Evidence


class Connection(_GraphModel):
    """A link from source to target. ``kind`` says why they are linked.

    A design without a kind means ``needs``, marked as inferred, so old designs work as before.
    """

    id: Id
    source: Id
    target: Id
    evidence: Evidence
    kind: LinkKind = "needs"
    kind_status: Literal["observed", "inferred", "stated", "proposed"] = "inferred"
    rights: list[Right] | None = Field(
        default=None,
        exclude_if=lambda rights: rights is None,
        description="What the source may do to the target, read from its permissions. Left out "
        "when the rights are not known, which means it may do anything.",
    )

    @field_validator("rights")
    @classmethod
    def one_of_each_right(cls, value: list[Right] | None) -> list[Right] | None:
        if value is None:
            return value
        if not value:
            raise ValueError("a link with known rights has at least one")
        if len({right.name for right in value}) != len(value):
            raise ValueError("a link can have each right only once")
        return value


def read_only(link: Connection) -> bool:
    """True only when the rights of a link are known and allow nothing but reading."""
    return link.rights is not None and all(right.name == "read" for right in link.rights)


class Graph(_GraphModel):
    nodes: list[Node] = Field(default_factory=list)
    connections: list[Connection] = Field(default_factory=list)

    @field_validator("nodes", "connections", mode="before")
    @classmethod
    def within_limits(cls, value: Any, info: ValidationInfo) -> Any:
        if not isinstance(value, list):
            return value
        if info.field_name == "nodes" and len(value) > MAX_NODES:
            raise _limit("A design", MAX_NODES, "parts", len(value))
        if info.field_name == "connections" and len(value) > MAX_CONNECTIONS:
            raise _limit("A design", MAX_CONNECTIONS, "links", len(value))
        return value

    @model_validator(mode="after")
    def validate_integrity(self) -> Self:
        ids: set[str] = set()
        items: list[Node | Connection] = [*self.nodes, *self.connections]
        for item in items:
            if item.id in ids:
                raise ValueError(f"duplicate ID: {item.id}")
            ids.add(item.id)

        node_ids = {node.id for node in self.nodes}
        for connection in self.connections:
            for endpoint in (connection.source, connection.target):
                if endpoint not in node_ids:
                    raise ValueError(
                        f"connection {connection.id} references missing node: {endpoint}"
                    )
        return self


def marked(graph: Graph, name: MarkName) -> list[str]:
    """Return the IDs of the parts that have a mark, in the order of the design."""
    return [node.id for node in graph.nodes if any(mark.name == name for mark in node.marks)]


def check_size(graph: Graph) -> None:
    """Refuse a generated design that has more parts or links than a design may have."""
    if len(graph.nodes) > MAX_NODES:
        raise ValueError(_limit("A design", MAX_NODES, "parts", len(graph.nodes)).message())
    if len(graph.connections) > MAX_CONNECTIONS:
        raise ValueError(
            _limit("A design", MAX_CONNECTIONS, "links", len(graph.connections)).message()
        )


# Parts that connect a cloud to the company's data centre, or a hub that may carry that link.
HYBRID_LINKS = frozenset(
    {
        "aws_customer_gateway",
        "aws_dx_connection",
        "aws_dx_gateway",
        "aws_dx_transit_virtual_interface",
        "aws_ec2_transit_gateway",
        "aws_ec2_transit_gateway_vpc_attachment",
        "aws_vpn_connection",
        "aws_vpn_gateway",
        "azurerm_express_route_circuit",
        "azurerm_local_network_gateway",
        "azurerm_virtual_network_gateway",
        "azurerm_virtual_network_gateway_connection",
        "google_compute_ha_vpn_gateway",
        "google_compute_interconnect",
        "google_compute_interconnect_attachment",
        "google_compute_router",
        "google_compute_vpn_gateway",
        "google_compute_vpn_tunnel",
        "google_network_connectivity_hub",
        "google_network_connectivity_spoke",
    }
)


def follow_requests(
    graph: Graph, *starts: str, avoid: Collection[str] = ()
) -> tuple[dict[str, str | None], list[str]]:
    """Follow ``needs`` and ``sends_to`` from source to target, never ``placed_in``.

    Returns the parent of every part that is reached for certain, in the order they are
    reached: shortest path first, ties broken by ID. Also returns the sorted IDs of the
    parts that can be reached only through a link of ``unknown`` meaning. Several starts
    begin together. A part in ``avoid`` is reached, but nothing is followed beyond it.
    """
    certain: dict[str, set[str]] = {}
    unclear: dict[str, set[str]] = {}
    for link in graph.connections:
        if link.kind != "placed_in":
            unclear.setdefault(link.source, set()).add(link.target)
        if link.kind in {"needs", "sends_to"}:
            certain.setdefault(link.source, set()).add(link.target)

    parents: dict[str, str | None] = dict.fromkeys(sorted(set(starts)))
    pending = deque(parents)
    while pending:
        current = pending.popleft()
        if current in avoid and parents[current] is not None:
            continue
        for target in sorted(certain.get(current, ())):
            if target not in parents:
                parents[target] = current
                pending.append(target)

    possible: set[str] = set()
    stack = [node for node in parents if node not in avoid or parents[node] is None]
    while stack:
        for target in unclear.get(stack.pop(), ()):
            if target not in parents and target not in possible:
                possible.add(target)
                if target not in avoid:
                    stack.append(target)
    return parents, sorted(possible)
