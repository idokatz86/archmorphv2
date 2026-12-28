from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from archmorph.graph import Connection, Evidence, Graph, Node, location_key

router = APIRouter(prefix="/api/compare", tags=["compare"])


def _same_field(field: str, old: Node, new: Node) -> bool:
    before = getattr(old, field)
    after = getattr(new, field)
    if field == "region" and isinstance(before, str) and isinstance(after, str):
        return location_key(before) == location_key(after)
    if field == "zones" and all(isinstance(zone, str) for zone in [*before, *after]):
        return [location_key(zone) for zone in before] == [location_key(zone) for zone in after]
    return bool(before == after)


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    before: Graph
    after: Graph


class FieldChange(BaseModel):
    before: Any
    after: Any


class NodeChange(BaseModel):
    id: str
    fields: dict[str, FieldChange]


class ConnectionChange(BaseModel):
    id: str
    fields: dict[str, FieldChange]


class NodeComparison(BaseModel):
    added: list[Node]
    removed: list[Node]
    changed: list[NodeChange]
    unchanged: int


class ConnectionComparison(BaseModel):
    added: list[Connection]
    removed: list[Connection]
    changed: list[ConnectionChange]
    unchanged: int


class EvidenceChange(BaseModel):
    item_type: Literal["node", "connection"]
    id: str
    before: Evidence
    after: Evidence


class CompareResult(BaseModel):
    nodes: NodeComparison
    connections: ConnectionComparison
    evidence_changes: list[EvidenceChange]


def compare_graphs(before: Graph, after: Graph) -> CompareResult:
    before_nodes = {node.id: node for node in before.nodes}
    after_nodes = {node.id: node for node in after.nodes}
    before_connections = {connection.id: connection for connection in before.connections}
    after_connections = {connection.id: connection for connection in after.connections}

    changed_nodes: list[NodeChange] = []
    unchanged_nodes = 0
    evidence_changes: list[EvidenceChange] = []
    for node_id in sorted(before_nodes.keys() & after_nodes.keys()):
        old = before_nodes[node_id]
        new = after_nodes[node_id]
        fields = {
            field: FieldChange(before=getattr(old, field), after=getattr(new, field))
            for field in Node.model_fields
            if field not in {"id", "evidence"}
            if not _same_field(field, old, new)
        }
        if fields:
            changed_nodes.append(NodeChange(id=node_id, fields=fields))
        else:
            unchanged_nodes += 1
        if old.evidence != new.evidence:
            evidence_changes.append(
                EvidenceChange(
                    item_type="node", id=node_id, before=old.evidence, after=new.evidence
                )
            )

    changed_connections: list[ConnectionChange] = []
    unchanged_connections = 0
    for connection_id in sorted(before_connections.keys() & after_connections.keys()):
        old_connection = before_connections[connection_id]
        new_connection = after_connections[connection_id]
        fields = {
            field: FieldChange(
                before=getattr(old_connection, field), after=getattr(new_connection, field)
            )
            for field in Connection.model_fields
            if field not in {"id", "evidence"}
            if getattr(old_connection, field) != getattr(new_connection, field)
        }
        if fields:
            changed_connections.append(ConnectionChange(id=connection_id, fields=fields))
        else:
            unchanged_connections += 1
        if old_connection.evidence != new_connection.evidence:
            evidence_changes.append(
                EvidenceChange(
                    item_type="connection",
                    id=connection_id,
                    before=old_connection.evidence,
                    after=new_connection.evidence,
                )
            )

    evidence_changes.sort(key=lambda change: (change.item_type, change.id))
    return CompareResult(
        nodes=NodeComparison(
            added=sorted(
                (after_nodes[item_id] for item_id in after_nodes.keys() - before_nodes.keys()),
                key=lambda node: node.id,
            ),
            removed=sorted(
                (before_nodes[item_id] for item_id in before_nodes.keys() - after_nodes.keys()),
                key=lambda node: node.id,
            ),
            changed=changed_nodes,
            unchanged=unchanged_nodes,
        ),
        connections=ConnectionComparison(
            added=sorted(
                (
                    after_connections[item_id]
                    for item_id in after_connections.keys() - before_connections.keys()
                ),
                key=lambda connection: connection.id,
            ),
            removed=sorted(
                (
                    before_connections[item_id]
                    for item_id in before_connections.keys() - after_connections.keys()
                ),
                key=lambda connection: connection.id,
            ),
            changed=changed_connections,
            unchanged=unchanged_connections,
        ),
        evidence_changes=evidence_changes,
    )


@router.post("", response_model=CompareResult)
def compare_endpoint(request: CompareRequest) -> CompareResult:
    return compare_graphs(request.before, request.after)
