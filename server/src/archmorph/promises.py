from collections import deque
from collections.abc import Collection, Mapping
from itertools import count
from typing import Annotated, Literal, Self

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from archmorph.catalog import resolve_terraform_type
from archmorph.graph import (
    HYBRID_LINKS,
    Connection,
    Evidence,
    Graph,
    Id,
    LinkKind,
    MarkName,
    Node,
    follow_requests,
    location_key,
    marked,
    parent_path,
    path_shortened_field,
    read_only,
    region_of,
)
from archmorph.stress import (
    Failure,
    NothingLostError,
    _zones,
    azure_region,
    azure_zones,
    failure_causes,
    home_region,
)
from archmorph.traffic import POSSIBLE_RECEIVER_CAPABILITIES

router = APIRouter(prefix="/api/promises", tags=["promises"])

MAX_PROMISES = 20
# Each source is followed on its own for ``never_carries_out``, so the lists stay short.
MAX_PROMISE_PARTS = 20
# any_zone runs the failure test once or twice for each zone.
MAX_ANY_ZONES = 12
# Rounds to find what is lost for certain in a design with links of unknown meaning. In a
# design with very many of them the search stops sooner, which makes the answer more careful.
MAX_ROUNDS = 12
MAX_ROUNDS_LARGE = 3
LARGE = 300
APPROVAL = "archmorph_approval_step"

PartIds = Annotated[list[Id], Field(min_length=1, max_length=MAX_PROMISE_PARTS)]


class MarkRef(BaseModel):
    """All the parts that have this mark, instead of a list of parts."""

    model_config = ConfigDict(extra="forbid")

    mark: MarkName


MARK_WORDS: dict[str, str] = {
    "sensitive": "sensitive",
    "open_to_outsiders": "open to outsiders",
    "way_out": "a way out",
}


class _Promise(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Id


class NeverReaches(_Promise):
    """None of the ``sources`` can reach any of the ``targets``."""

    kind: Literal["never_reaches"]
    sources: PartIds
    targets: PartIds | MarkRef


class OnlyWithApproval(_Promise):
    """The ``sources`` reach the ``targets`` only through a person's approval step."""

    kind: Literal["only_with_approval"]
    sources: PartIds
    targets: PartIds


class NeverCarriesOut(_Promise):
    """No part in ``sources`` can reach both a part in ``data`` and a part in ``exits``."""

    kind: Literal["never_carries_out"]
    sources: PartIds
    data: PartIds | MarkRef
    exits: PartIds | MarkRef


class Loss(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["node", "zone", "region", "any_zone"] = Field(
        description="any_zone loses each zone in the design, one at a time."
    )
    value: Id | None = Field(
        default=None, description="The part, zone or region that is lost. Not for any_zone."
    )
    region: Id | None = Field(
        default=None,
        description="Only for an Azure zone, when the design has zones in several Azure regions.",
    )

    @model_validator(mode="after")
    def value_only_when_named(self) -> Self:
        if self.type == "any_zone":
            if self.value is not None:
                raise ValueError("any_zone takes no value")
        elif self.value is None or not self.value.strip():
            raise ValueError(f"a {self.type} loss needs a value")
        return self


class KeepsWorking(_Promise):
    """The ``parts`` still work when ``loss`` is lost."""

    kind: Literal["keeps_working"]
    parts: PartIds
    loss: Loss


Promise = Annotated[
    NeverReaches | OnlyWithApproval | NeverCarriesOut | KeepsWorking,
    Field(discriminator="kind"),
]


class PromiseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: Graph
    promises: list[Promise] = Field(min_length=1, max_length=MAX_PROMISES)


class Way(BaseModel):
    path: list[str]
    path_shortened: bool = path_shortened_field()


class Missing(BaseModel):
    """The link or part about which a fact is missing, and the fact."""

    link_id: str | None = Field(default=None, exclude_if=lambda value: value is None)
    node_id: str | None = Field(default=None, exclude_if=lambda value: value is None)
    fact: str


class PromiseAnswer(BaseModel):
    """``ways`` hold the shortest way that breaks the promise, from source to target.
    ``never_carries_out`` has two: to the data and to the exit. ``keeps_working`` has the
    way from what was ``lost`` to the part, and its ``status``."""

    id: str
    kind: str
    answer: Literal["holds", "broken", "cannot_tell"]
    ways: list[Way] = Field(default_factory=list)
    lost: Failure | None = Field(default=None, exclude_if=lambda value: value is None)
    status: Literal["failed", "unreachable"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    missing: list[Missing] = Field(default_factory=list)
    checked_parts: int = 0
    checked_ways: int = 0
    relies_on: list[str] = Field(default_factory=list)
    weakened: list[str] = Field(default_factory=list)


class PromiseResult(BaseModel):
    answers: list[PromiseAnswer]


def _way(path: list[str]) -> Way:
    """Return a way, shortened like every other path in an answer."""
    parents: dict[str, str | None] = dict(zip(path, [None, *path[:-1]], strict=True))
    shown, shortened = parent_path(path[-1], parents)
    return Way(path=shown, path_shortened=shortened)


def _full_path(node_id: str, parents: Mapping[str, str | None]) -> list[str]:
    """Return the whole path from a root to a node; ``_way`` shortens it once."""
    path = []
    current: str | None = node_id
    while current is not None:
        path.append(current)
        current = parents[current]
    return path[::-1]


def _relies_on(graph: Graph) -> list[str]:
    facts = sum(1 + len(node.marks) for node in graph.nodes) + 2 * len(graph.connections)
    guessed = sum(
        (node.evidence.status == "inferred")
        + sum(mark.evidence.status == "inferred" for mark in node.marks)
        for node in graph.nodes
    ) + sum(
        (link.evidence.status == "inferred") + (link.kind_status == "inferred")
        for link in graph.connections
    )
    return [
        f"{guessed} of {facts} facts in the design were guessed, not read or stated.",
        "Links that were not read, such as network rules and permissions, cannot be checked.",
    ]


def _with_receivers(graph: Graph) -> Graph:
    """Add a link of unknown meaning to each part that may get the requests of another.

    A load balancer, queue or topic without a ``sends_to`` link does not say where its
    requests go, so they may go to every part that needs it. A part that connects to a data
    centre, such as a VPN gateway, carries requests both ways, so they may also go back along
    its links. The ID of such a link is the ID of the part that does not say it.
    """
    senders = {link.source for link in graph.connections if link.kind == "sends_to"}
    silent = {
        node.id
        for node in graph.nodes
        if node.id not in senders
        and (match := resolve_terraform_type(node.kind))
        and match[0].name in POSSIBLE_RECEIVER_CAPABILITIES
    }
    tunnels = {node.id for node in graph.nodes if node.kind in HYBRID_LINKS}
    known = {(link.source, link.target) for link in graph.connections if link.kind != "placed_in"}
    receivers = [
        link.model_copy(
            update={
                "id": link.source
                if link.source in tunnels and link.target not in tunnels
                else link.target,
                "source": link.target,
                "target": link.source,
                "kind": "unknown",
                "rights": None,
            }
        )
        for link in graph.connections
        if (link.kind == "needs" and link.target in silent)
        or (
            link.kind != "placed_in"
            and tunnels & {link.source, link.target}
            and (link.target, link.source) not in known
        )
    ]
    if not receivers:
        return graph
    return graph.model_copy(update={"connections": [*graph.connections, *receivers]})


class _Reach:
    """What a set of parts reaches by the rules of ``follow_requests``."""

    def __init__(self, graph: Graph, starts: Collection[str], avoid: Collection[str] = ()):
        self.graph = graph
        self.avoid = avoid
        self.parents, possible = follow_requests(graph, *starts, avoid=avoid)
        self.possible = set(possible)
        self.depth: dict[str, int] = {}
        for node_id, parent in self.parents.items():
            self.depth[node_id] = 0 if parent is None else self.depth[parent] + 1

    def _passes(self, node_id: str) -> bool:
        return node_id not in self.avoid or self.parents.get(node_id, "") is None

    def nearest(self, targets: Collection[str]) -> str | None:
        found = [(self.depth[node_id], node_id) for node_id in targets if node_id in self.parents]
        return min(found)[1] if found else None

    def path(self, node_id: str) -> list[str]:
        return _full_path(node_id, self.parents)

    def counts(self) -> tuple[int, int]:
        walked = {node_id for node_id in [*self.parents, *self.possible] if self._passes(node_id)}
        ways = sum(
            link.kind != "placed_in" and link.source in walked for link in self.graph.connections
        )
        return len(self.parents) + len(self.possible), ways

    def unknown_link(self, target: str) -> str:
        """Return the link of unknown meaning nearest to ``target`` on a way to it."""
        incoming: dict[str, list[tuple[str, str]]] = {}
        for link in self.graph.connections:
            if link.kind != "placed_in":
                incoming.setdefault(link.target, []).append((link.id, link.source))
        seen = {target}
        pending = deque([target])
        while pending:
            for link_id, source in sorted(incoming.get(pending.popleft(), [])):
                if not self._passes(source):
                    continue
                if source in self.parents:
                    return link_id
                if source in self.possible and source not in seen:
                    seen.add(source)
                    pending.append(source)
        raise AssertionError("a part reached through an unknown link has such a link")

    def missing(self, targets: Collection[str]) -> list[Missing]:
        found = []
        tunnels = {node.id for node in self.graph.nodes if node.kind in HYBRID_LINKS}
        for target in sorted(set(targets) & self.possible):
            link_id = self.unknown_link(target)
            if link_id in tunnels:
                fact = (
                    "This part connects to a data centre and carries requests both ways, but the "
                    f"design has links one way only. If requests go on from it, {target} can be "
                    "reached."
                )
                found.append(Missing(node_id=link_id, fact=fact))
            elif link_id in self.parents or link_id in self.possible:
                fact = (
                    "It is not known where this part sends its requests. If they go to a part "
                    f"that needs it, {target} can be reached."
                )
                found.append(Missing(node_id=link_id, fact=fact))
            else:
                fact = (
                    "What this link means is not known. If it carries requests or a need, "
                    f"{target} can be reached."
                )
                found.append(Missing(link_id=link_id, fact=fact))
        return found


def _parts(group: list[str] | MarkRef) -> list[str]:
    """The parts of a group after ``_resolve_marks`` has put parts in place of a mark."""
    if isinstance(group, MarkRef):
        raise AssertionError("a mark is resolved before a promise is checked")
    return group


def _check_reach(
    graph: Graph, promise: NeverReaches | OnlyWithApproval, facts: list[str]
) -> PromiseAnswer:
    return _reach_answer(graph, promise, facts)[0]


def _reach_answer(
    graph: Graph, promise: NeverReaches | OnlyWithApproval, facts: list[str]
) -> tuple[PromiseAnswer, int]:
    """Return the answer and, when it is broken, the full length of the way before
    ``_way`` shortens it."""
    avoid: set[str] = set()
    if promise.kind == "only_with_approval":
        avoid = {node.id for node in graph.nodes if node.kind == APPROVAL}
        # A link that may only read changes nothing, so it needs no approval.
        graph = graph.model_copy(
            update={"connections": [link for link in graph.connections if not read_only(link)]}
        )
    reach = _Reach(graph, promise.sources, avoid)
    answer = PromiseAnswer(id=promise.id, kind=promise.kind, answer="holds")
    if (hit := reach.nearest(_parts(promise.targets))) is not None:
        answer.answer = "broken"
        answer.ways = [_way(reach.path(hit))]
        return answer, reach.depth[hit]
    if missing := reach.missing(_parts(promise.targets)):
        answer.answer = "cannot_tell"
        answer.missing = missing
        return answer, 0
    answer.checked_parts, answer.checked_ways = reach.counts()
    answer.relies_on = facts
    return answer, 0


def _check_each_source(graph: Graph, promise: NeverReaches, facts: list[str]) -> PromiseAnswer:
    """Check each source against the targets other than itself, when a mark made a source
    also a target. A source does not reach itself, but it may reach another marked source."""
    targets = _parts(promise.targets)
    if not set(targets) & set(promise.sources):
        return _check_reach(graph, promise, facts)
    checked = [
        _reach_answer(
            graph, promise.model_copy(update={"sources": [source], "targets": others}), facts
        )
        for source in sorted(set(promise.sources))
        if (others := [target for target in targets if target != source])
    ]
    answers = [answer for answer, _ in checked]
    # Compare the full ways: the shown ones are shortened to the same length when long.
    if broken := [(depth, answer) for answer, depth in checked if answer.answer == "broken"]:
        return min(broken, key=lambda item: item[0])[1]
    if unknown := [answer for answer in answers if answer.answer == "cannot_tell"]:
        missing = {
            (item.link_id, item.node_id, item.fact): item
            for answer in unknown
            for item in answer.missing
        }
        return unknown[0].model_copy(update={"missing": list(missing.values())})
    return answers[0].model_copy(
        update={
            "checked_parts": sum(answer.checked_parts for answer in answers),
            "checked_ways": sum(answer.checked_ways for answer in answers),
        }
    )


def _check_carries_out(graph: Graph, promise: NeverCarriesOut, facts: list[str]) -> PromiseAnswer:
    answer = PromiseAnswer(id=promise.id, kind=promise.kind, answer="holds")
    best: tuple[int, list[str], list[str]] | None = None
    missing: list[Missing] = []
    parts = ways = 0
    data_parts, exit_parts = _parts(promise.data), _parts(promise.exits)
    for source in sorted(set(promise.sources)):
        reach = _Reach(graph, [source])
        data, exit_ = reach.nearest(data_parts), reach.nearest(exit_parts)
        if data is not None and exit_ is not None:
            to_data, to_exit = reach.path(data), reach.path(exit_)
            if best is None or len(to_data) + len(to_exit) < best[0]:
                best = (len(to_data) + len(to_exit), to_data, to_exit)
            continue
        maybe_data = data is not None or bool(reach.possible & set(data_parts))
        maybe_exit = exit_ is not None or bool(reach.possible & set(exit_parts))
        if maybe_data and maybe_exit and not missing:
            missing = reach.missing([*data_parts, *exit_parts])
        counted = reach.counts()
        parts, ways = parts + counted[0], ways + counted[1]
    if best is not None:
        answer.answer = "broken"
        answer.ways = [_way(best[1]), _way(best[2])]
    elif missing:
        answer.answer = "cannot_tell"
        answer.missing = missing
    else:
        answer.checked_parts, answer.checked_ways = parts, ways
        answer.relies_on = facts
    return answer


def _in_another_region(node: Node, loss: Failure) -> bool:
    """A part without a known zone cannot be in a zone of a region that it is not in."""
    home = home_region(node)
    if node.provider == "azure":
        lost = region_of("azure", loss.region) if loss.region else None
    else:
        lost = region_of(node.provider, loss.value)
        if lost == location_key(loss.value):  # Not the name of a zone in this cloud.
            return False
    return home is not None and lost is not None and home != lost


def _location_known(node: Node, loss: Failure) -> bool:
    if loss.type == "zone":
        zones = _zones(node)
        if node.provider == "azure" and not node.region and zones == {location_key(loss.value)}:
            return False
        return bool(zones) or _in_another_region(node, loss)
    if loss.type == "region":
        return home_region(node) is not None
    return True


# Stands for the zones of a design that has only Azure zones without a region. No part is
# lost for certain then, but the parts with an unknown place may be.
_NO_ZONE = Failure(type="zone", value="any")
# Statuses of the parts that a loss affects, by part ID.
Statuses = dict[str, str]
LOST = {"failed", "unreachable"}
# The statuses of a run, and the part that each affected part is affected because of.
Run = tuple[Statuses, dict[str, str | None]]


class _Links:
    """The links of a design, indexed for the searches that explain a loss."""

    def __init__(self, graph: Graph) -> None:
        self.incoming: dict[str, list[Connection]] = {}
        self.outgoing: dict[str, list[Connection]] = {}
        self.senders: dict[str, list[str]] = {}
        self.may_send: dict[str, list[str]] = {}
        self.may_senders: dict[str, list[str]] = {}
        for link in sorted(graph.connections, key=lambda link: (link.source, link.id)):
            self.incoming.setdefault(link.target, []).append(link)
            self.outgoing.setdefault(link.source, []).append(link)
            if link.kind == "sends_to":
                self.senders.setdefault(link.target, []).append(link.source)
            if link.kind in {"sends_to", "unknown"}:
                self.may_send.setdefault(link.source, []).append(link.target)
                self.may_senders.setdefault(link.target, []).append(link.source)
        # The worst case for failure: a link of unknown meaning is a need.
        self.worst = graph.model_copy(
            update={
                "connections": [
                    link.model_copy(update={"kind": "needs"}) if link.kind == "unknown" else link
                    for link in graph.connections
                ]
            }
        )

        self.graph = graph
        self.unknown = [link for link in graph.connections if link.kind == "unknown"]
        # No part may have an ID that begins like those of the stand-ins.
        taken = [node.id for node in graph.nodes]
        self.spare = next(
            f"spare{i}" for i in count() if not any(n.startswith(f"spare{i}") for n in taken)
        )

    def _helped(self, known: Statuses) -> Graph:
        """The design in which each link of unknown meaning helps as much as it can: a part
        that works is one more receiver, place or sender. Parts that always work stand in
        for them, so that such a link never does harm here."""
        evidence = Evidence(source="Stands in for a link of unknown meaning.", status="inferred")
        kinds = {node.id: node.kind for node in self.graph.nodes}
        places: dict[str, str] = {}
        pairs: set[tuple[str, str, LinkKind]] = {(self.spare, f"{self.spare}:receiver", "sends_to")}
        for link in self.unknown:
            if known.get(link.target) != "failed":
                place = places.setdefault(kinds[link.target], f"{self.spare}:{len(places)}")
                pairs.add((link.source, place, "placed_in"))
                pairs.add((link.source, f"{self.spare}:receiver", "sends_to"))
            if known.get(link.source) not in LOST:
                pairs.add((self.spare, link.target, "sends_to"))
        stand_ins = {self.spare: "", f"{self.spare}:receiver": ""} | {
            place: kind for kind, place in places.items()
        }
        return self.graph.model_copy(
            update={
                "nodes": [
                    *self.graph.nodes,
                    *(
                        Node(
                            id=node_id,
                            name="Stand-in",
                            kind=kind or "stand_in",
                            provider="other",
                            evidence=evidence,
                        )
                        for node_id, kind in stand_ins.items()
                    ),
                ],
                "connections": [
                    *self.graph.connections,
                    *(
                        Connection.model_construct(
                            id=f"{self.spare}:{index}",
                            source=source,
                            target=target,
                            kind=kind,
                            evidence=evidence,
                        )
                        for index, (source, target, kind) in enumerate(sorted(pairs))
                    ),
                ],
            }
        )

    def surest(self, loss: Failure) -> Run:
        """What is lost whatever the links of unknown meaning mean.

        It begins with the most help and takes help away that comes from a part that is
        itself lost, until nothing changes. Stopping early only makes the answer more
        careful, because too little is then said to be lost.
        """
        known: Statuses = {}
        causes: dict[str, str | None] = {}
        for _ in range(MAX_ROUNDS if len(self.unknown) <= LARGE else MAX_ROUNDS_LARGE):
            design = self._helped(known) if self.unknown else self.graph
            result, causes = failure_causes(design, loss)
            statuses: Statuses = {effect.node_id: effect.status for effect in result.affected}
            if statuses == known or not self.unknown:
                return statuses, causes
            known = statuses
        return known, causes

    def possible(self, worst: Statuses) -> Statuses:
        """Add the worst case for reaching a part: a link of unknown meaning carries
        requests. A part may not be reached when requests may come to it from a part that
        may be lost, and every part that surely sends to it may be lost too."""
        failed = {node_id for node_id, status in worst.items() if status == "failed"}
        cut: set[str] = set()
        pending = deque(sorted(failed))
        while pending:
            for target in self.may_send.get(pending.popleft(), []):
                if target not in failed and target not in cut:
                    cut.add(target)
                    pending.append(target)
        check = deque(sorted(cut))
        while check:
            node_id = check.popleft()
            if node_id in cut and (
                any(s not in failed and s not in cut for s in self.senders.get(node_id, []))
                or not any(s in failed or s in cut for s in self.may_senders.get(node_id, []))
            ):
                cut.discard(node_id)
                check.extend(t for t in self.may_send.get(node_id, []) if t in cut)
        statuses = {n: status for n, status in worst.items() if status != "unreachable"}
        return statuses | dict.fromkeys(cut, "unreachable")

    def causes(
        self, part: str, worst: Statuses, best: Statuses, lost: Collection[str]
    ) -> list[tuple[str, Connection | None, bool]]:
        """Every unknown fact that the stop of ``part`` in the worst case rests on, and
        whether that fact could save the part rather than stop it."""
        found: list[tuple[str, Connection | None, bool]] = []
        seen = {part}
        pending = deque([part])
        while pending:
            current = pending.popleft()
            if current in lost:
                found.append((current, None, False))
                continue
            ahead = []
            if worst.get(current) == "failed":
                links = self.outgoing.get(current, [])
                shares = any(
                    link.kind in {"sends_to", "placed_in"} and worst.get(link.target) == "failed"
                    for link in links
                )
                for link in links:
                    if worst.get(link.target) != "failed":
                        if link.kind == "unknown" and shares:
                            found.append((current, link, True))
                        continue
                    if link.kind == "unknown":
                        found.append((current, link, False))
                    ahead.append(link.target)
            if worst.get(current) == "unreachable":
                for link in self.incoming.get(current, []):
                    if link.kind not in {"sends_to", "unknown"}:
                        continue
                    if worst.get(link.source) not in LOST:
                        if link.kind == "unknown":
                            found.append((current, link, True))
                        continue
                    if link.kind == "unknown":
                        found.append((current, link, False))
                    ahead.append(link.source)
            for node_id in ahead:
                if node_id not in seen and best.get(node_id) != worst.get(node_id):
                    seen.add(node_id)
                    pending.append(node_id)
        return found


def _check_keeps_working(
    graph: Graph, promise: KeepsWorking, links: _Links, cache: dict[tuple[str, ...], Run]
) -> PromiseAnswer:
    nodes = {node.id: node for node in graph.nodes}
    extra: set[str] = set()
    known_azure = azure_zones(graph)
    if promise.loss.type == "any_zone":
        zones: list[tuple[str, str | None]] = [
            (zone, None)
            for zone in sorted({z for n in graph.nodes if n.provider != "azure" for z in _zones(n)})
        ]
        zones += [
            (zone, region)
            for region, zone in sorted((r or "", z) for r, z in known_azure)
            if region
        ]
        if not zones and not known_azure:
            raise ValueError(f"Promise {promise.id}: the design has no zone to lose.")
        if len(zones) > MAX_ANY_ZONES:
            raise ValueError(
                f"Promise {promise.id}: any_zone can lose at most {MAX_ANY_ZONES} zones one at "
                f"a time; this design has {len(zones)}. Name one zone instead."
            )
        losses = [Failure(type="zone", value=zone, region=region) for zone, region in zones]
        losses = losses or [_NO_ZONE]
        # An Azure zone without a region cannot be named, so each part in one may be lost.
        extra = {
            n.id
            for n in graph.nodes
            if n.provider == "azure" and len(_zones(n)) == 1 and not n.region
        }
    else:
        value = promise.loss.value or ""
        if promise.loss.type == "node" and value not in nodes:
            raise ValueError(
                f"Promise {promise.id}: part {promise.loss.value} is not in the design."
            )
        loss = Failure(type=promise.loss.type, value=value, region=promise.loss.region)
        if loss.type == "zone" and loss.region is None:
            loss.region = azure_region(graph, loss, location_key(value))
        losses = [loss]

    def run(case: str, loss: Failure, also_lost: set[str]) -> Run:
        key = (case, loss.type, loss.value, loss.region or "")
        if key not in cache:
            if case == "best":
                cache[key] = links.surest(loss)
            else:
                design = graph if case == "plain" else links.worst
                result, causes = failure_causes(design, loss, also_lost=also_lost)
                statuses = {effect.node_id: effect.status for effect in result.affected}
                cache[key] = (dict(statuses), causes)
        return cache[key]

    broken: tuple[int, Failure, list[str], Literal["failed", "unreachable"]] | None = None
    missing: dict[tuple[str | None, str | None], Missing] = {}
    weakened: set[str] = set()
    for loss in losses:
        nowhere: NothingLostError | None = None
        best: Statuses = {}
        parents: Mapping[str, str | None] = {}
        if loss is not _NO_ZONE:
            try:
                best, parents = run("plain", loss, set())
            except NothingLostError as error:
                # Parts with an unknown region may still be there. If that changes nothing,
                # the region is refused, because it may be a typing error.
                if loss.type != "region":
                    raise
                nowhere = error
        # Help only saves parts, so without a loss here nothing is lost for certain.
        if links.unknown and any(best.get(part) in LOST for part in promise.parts):
            best, parents = run("best", loss, set())
        hit = [part for part in promise.parts if best.get(part) in LOST]
        if hit:
            for part in hit:
                path = _full_path(part, parents)
                if broken is None or len(path) < broken[0]:
                    status: Literal["failed", "unreachable"] = (
                        "failed" if best[part] == "failed" else "unreachable"
                    )
                    broken = (len(path), loss, path, status)
            continue
        if broken is not None:
            continue
        lost = {n.id for n in graph.nodes if not _location_known(n, loss)} | extra
        if nowhere and not lost:
            raise nowhere
        if loss is _NO_ZONE and not lost:
            continue
        worst = links.possible(run("any_zone" if extra else "worst", loss, lost)[0])
        for part in promise.parts:
            if worst.get(part) in LOST:
                doubts = links.causes(part, worst, best, lost) or [(part, None, False)]
                for node_id, link, saves in doubts:
                    sends = link is not None and worst.get(link.target) == "unreachable"
                    item = _doubt(node_id, link, loss, nodes, node_id in extra, sends, saves)
                    missing.setdefault((item.link_id, item.node_id), item)
            elif part in best:
                weakened.add(part)
        if nowhere and not missing:
            raise nowhere

    answer = PromiseAnswer(id=promise.id, kind=promise.kind, answer="holds")
    if broken is not None:
        answer.answer = "broken"
        answer.lost, answer.ways, answer.status = broken[1], [_way(broken[2])], broken[3]
    elif missing:
        answer.answer = "cannot_tell"
        answer.missing = sorted(missing.values(), key=lambda m: (m.link_id or "", m.node_id or ""))
    else:
        answer.checked_parts = len(graph.nodes) * len(losses)
        answer.checked_ways = len(graph.connections) * len(losses)
        answer.relies_on = [
            *_relies_on(graph),
            *(
                ["Azure zone numbers are taken to be those of one subscription."]
                if known_azure and promise.loss.type in {"zone", "any_zone"}
                else []
            ),
        ]
        answer.weakened = sorted(weakened)
    return answer


def _doubt(
    part: str,
    link: Connection | None,
    loss: Failure,
    nodes: Mapping[str, Node],
    azure: bool,
    sends: bool,
    saves: bool,
) -> Missing:
    """Name the missing fact that leaves the fate of a part open."""
    if link is not None and saves:
        return Missing(
            link_id=link.id,
            fact=f"What this link means is not known. If requests also go from {link.source} "
            f"to {link.target}, {part} may keep working.",
        )
    if link is not None and sends:
        return Missing(
            link_id=link.id,
            fact=f"What this link means is not known. If {link.source} sends requests to "
            f"{link.target}, {link.target} may not be reached.",
        )
    if link is not None:
        return Missing(
            link_id=link.id,
            fact=f"What this link means is not known. If {link.source} needs {link.target}, "
            "it may stop.",
        )
    if azure:
        return Missing(
            node_id=part,
            fact="The region of this part is not known, and an Azure zone is only known "
            "together with its region.",
        )
    if not _location_known(nodes[part], loss):
        place = "zone" if loss.type == "zone" else "region"
        return Missing(node_id=part, fact=f"The {place} of this part is not known.")
    return Missing(node_id=part, fact="It is not known whether this part keeps working.")


def _check_ids(graph: Graph, promises: list[Promise]) -> None:
    nodes = {node.id for node in graph.nodes}
    seen: set[str] = set()
    for promise in promises:
        if promise.id in seen:
            raise ValueError(f"Two promises have the ID {promise.id}.")
        seen.add(promise.id)
        groups: list[list[str] | MarkRef]
        if isinstance(promise, KeepsWorking):
            groups = [promise.parts]
        elif isinstance(promise, NeverCarriesOut):
            groups = [promise.sources, promise.data, promise.exits]
        else:
            groups = [promise.sources, promise.targets]
        for group in groups:
            if isinstance(group, MarkRef):
                continue
            for part in group:
                if part not in nodes:
                    raise ValueError(f"Promise {promise.id}: part {part} is not in the design.")
        lists: list[set[str]] = [set(group) for group in groups if not isinstance(group, MarkRef)]
        if len(lists) > 1 and (same := lists[0] & set().union(*lists[1:])):
            raise ValueError(
                f"Promise {promise.id}: {min(same)} cannot be both a source and a target."
            )


def _resolve_marks(
    graph: Graph, promise: Promise
) -> tuple[Promise, PromiseAnswer | None, list[str]]:
    """Put the parts that have a mark in place of the mark.

    Returns the promise, an answer of cannot tell when no part has a mark that it names, and
    what the answer relies on because of the marks.
    """
    if isinstance(promise, NeverReaches):
        fields = ["targets"]
    elif isinstance(promise, NeverCarriesOut):
        fields = ["data", "exits"]
    else:
        return promise, None, []
    update: dict[str, list[str]] = {}
    missing: list[Missing] = []
    facts: list[str] = []
    for field in fields:
        group = getattr(promise, field)
        if not isinstance(group, MarkRef):
            continue
        words = MARK_WORDS[group.mark]
        parts = marked(graph, group.mark)
        # A part does not reach itself, so for never_reaches a marked source counts only for
        # the other sources; ``_check_each_source`` checks it so.
        usable = any(
            not isinstance(promise, NeverReaches)
            or any(part != source for source in promise.sources)
            for part in parts
        )
        if not usable:
            missing.append(
                Missing(
                    fact=f"No part in the design is marked {words}"
                    + (", other than the sources" if parts else "")
                    + ". Mark the parts that are, or name them."
                )
            )
        update[field] = parts
        facts.append(
            f"Only the parts marked {words} were taken as {words}. A part without the mark "
            "may still be one."
        )
    if missing:
        answer = PromiseAnswer(
            id=promise.id, kind=promise.kind, answer="cannot_tell", missing=missing
        )
        return promise, answer, facts
    return promise.model_copy(update=update), None, facts


def check_promises(graph: Graph, promises: list[Promise]) -> PromiseResult:
    """Answer each promise with holds, broken or cannot tell, by code only."""
    _check_ids(graph, promises)
    cache: dict[tuple[str, ...], Run] = {}
    links: _Links | None = None
    answers = []
    requests = _with_receivers(graph)
    facts = _relies_on(graph)
    for promise in promises:
        promise, unknown, mark_facts = _resolve_marks(graph, promise)
        if unknown is not None:
            answers.append(unknown)
        elif isinstance(promise, KeepsWorking):
            links = links or _Links(graph)
            answers.append(_check_keeps_working(graph, promise, links, cache))
        elif isinstance(promise, NeverCarriesOut):
            answers.append(_check_carries_out(requests, promise, [*mark_facts, *facts]))
        elif isinstance(promise, NeverReaches):
            answers.append(_check_each_source(requests, promise, [*mark_facts, *facts]))
        else:
            answers.append(_check_reach(requests, promise, [*mark_facts, *facts]))
    return PromiseResult(answers=answers)


@router.post("/check", response_model=PromiseResult)
def check(request: PromiseRequest) -> PromiseResult:
    """Check 1 to 20 promises on a design."""
    try:
        return check_promises(request.graph, request.promises)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
