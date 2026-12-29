from collections import Counter
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from archmorph.graph import Connection, Evidence, Graph, Node, Setting, SettingName, location_key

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


class SettingChange(BaseModel):
    name: SettingName
    before: Setting | None = Field(description="Null when an inbound rule is new.")
    after: Setting | None = Field(description="Null when an inbound rule was removed.")


class NodeChange(BaseModel):
    id: str
    fields: dict[str, FieldChange]
    settings: list[SettingChange] = Field(default_factory=list)


_RuleKey = tuple[str | None, str | None]


def _rule_changes(before: list[Setting], after: list[Setting]) -> list[SettingChange]:
    """Compare inbound rules as sets. A rule that only became known or unknown is no change.

    A known rule that appears is not reported when the old version had a rule that is not
    known and could be the same one, and the same the other way round. A rule that is not
    known may stand for any number of rules, such as a list held in a variable.
    """

    def split(
        rules: list[Setting],
    ) -> tuple[Counter[_RuleKey], Counter[_RuleKey], dict[_RuleKey, Setting]]:
        known: Counter[_RuleKey] = Counter()
        unknown: Counter[_RuleKey] = Counter()
        first: dict[_RuleKey, Setting] = {}
        for rule in rules:
            key = (rule.value if isinstance(rule.value, str) else None, rule.ports)
            if key[0] is None or key[1] is None:
                unknown[key] += 1
            else:
                known[key] += 1
                first.setdefault(key, rule)
        return known, unknown, first

    known_before, unknown_before, first_before = split(before)
    known_after, unknown_after, first_after = split(after)

    def remaining(changes: Counter[_RuleKey], spare: Counter[_RuleKey]) -> list[_RuleKey]:
        return [
            key
            for key in sorted(changes.elements(), key=repr)
            if not any(
                all(
                    part is None or part == known
                    for part, known in zip(candidate, key, strict=True)
                )
                for candidate in spare
            )
        ]

    added = remaining(known_after - known_before, unknown_before - unknown_after)
    removed = remaining(known_before - known_after, unknown_after - unknown_before)
    return [
        *(SettingChange(name="inbound_rule", before=None, after=first_after[key]) for key in added),
        *(
            SettingChange(name="inbound_rule", before=first_before[key], after=None)
            for key in removed
        ),
    ]


def _setting_changes(old: Node, new: Node, rules_known: bool) -> list[SettingChange]:
    """List settings whose known value changed. A setting that is missing is not known.

    Inbound rules are compared only when both designs record settings: a part with no rule
    is then closed, not unknown.
    """
    before = {setting.name: setting for setting in old.settings if setting.name != "inbound_rule"}
    after = {setting.name: setting for setting in new.settings if setting.name != "inbound_rule"}
    changes = [
        SettingChange(name=name, before=before[name], after=after[name])
        for name in sorted(before.keys() & after.keys())
        if before[name].value is not None
        and after[name].value is not None
        and (type(before[name].value), before[name].value)
        != (type(after[name].value), after[name].value)
    ]
    if not rules_known:
        return changes
    rules = _rule_changes(
        [setting for setting in old.settings if setting.name == "inbound_rule"],
        [setting for setting in new.settings if setting.name == "inbound_rule"],
    )
    return [*rules, *changes]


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

    # A design with no setting at all, such as one saved before settings were read, did not
    # record its inbound rules; it does not say they were closed.
    rules_known = any(node.settings for node in before.nodes) and any(
        node.settings for node in after.nodes
    )
    changed_nodes: list[NodeChange] = []
    unchanged_nodes = 0
    evidence_changes: list[EvidenceChange] = []
    for node_id in sorted(before_nodes.keys() & after_nodes.keys()):
        old = before_nodes[node_id]
        new = after_nodes[node_id]
        fields = {
            field: FieldChange(before=getattr(old, field), after=getattr(new, field))
            for field in Node.model_fields
            if field not in {"id", "evidence", "settings"}
            if not _same_field(field, old, new)
        }
        settings = _setting_changes(old, new, rules_known)
        if fields or settings:
            changed_nodes.append(NodeChange(id=node_id, fields=fields, settings=settings))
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
