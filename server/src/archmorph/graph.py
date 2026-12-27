from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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
    provider: Literal["aws", "azure", "gcp", "other"]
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
