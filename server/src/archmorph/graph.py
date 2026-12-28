import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Provider = Literal["aws", "azure", "gcp", "other"]

_GCP_LOCATION = re.compile(r"(?P<region>[a-z]+-[a-z]+[0-9]+)(?P<zone>-[a-z])?")
_AWS_LOCATION = re.compile(r"(?P<region>[a-z]{2}(?:-[a-z]+)+-[0-9]+)(?P<zone>[a-z])?")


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
    source: str
    status: Literal["observed", "inferred", "stated"]

    @field_validator("source")
    @classmethod
    def source_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("evidence source must not be blank")
        return value


class Node(_GraphModel):
    id: str
    name: str
    kind: str
    provider: Provider
    region: str | None = None
    zones: list[str] = Field(default_factory=list)
    evidence: Evidence

    @field_validator("zones")
    @classmethod
    def zones_must_not_be_blank(cls, value: list[str]) -> list[str]:
        if any(not zone.strip() for zone in value):
            raise ValueError("zone names must not be blank")
        return value


class Connection(_GraphModel):
    id: str
    source: str
    target: str
    evidence: Evidence


class Graph(_GraphModel):
    nodes: list[Node] = Field(default_factory=list)
    connections: list[Connection] = Field(default_factory=list)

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
