from collections import deque
from collections.abc import Collection, Mapping
from typing import Annotated, Literal, Self

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from archmorph.graph import (
    Connection,
    Graph,
    Id,
    Label,
    Node,
    follow_requests,
    parent_path,
    path_shortened_field,
    region_of,
)
from archmorph.stress import Effect, Failure, FailureResult, _zones, analyze_failure

router = APIRouter(prefix="/api/promises", tags=["promises"])

MAX_PROMISES = 20
# Each source is followed on its own for ``never_carries_out``, so the lists stay short.
MAX_PROMISE_PARTS = 20
# any_zone runs the failure test once or twice for each zone.
MAX_ANY_ZONES = 12
APPROVAL = "archmorph_approval_step"

PartIds = Annotated[list[Id], Field(min_length=1, max_length=MAX_PROMISE_PARTS)]


class _Promise(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Id


class NeverReaches(_Promise):
    """None of the ``sources`` can reach any of the ``targets``."""

    kind: Literal["never_reaches"]
    sources: PartIds
    targets: PartIds


class OnlyWithApproval(_Promise):
    """The ``sources`` reach the ``targets`` only through a person's approval step."""

    kind: Literal["only_with_approval"]
    sources: PartIds
    targets: PartIds


class NeverCarriesOut(_Promise):
    """No part in ``sources`` can reach both a part in ``data`` and a part in ``exits``."""

    kind: Literal["never_carries_out"]
    sources: PartIds
    data: PartIds
    exits: PartIds


class Loss(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["node", "zone", "region", "any_zone"] = Field(
        description="any_zone loses each zone in the design, one at a time."
    )
    value: Label | None = Field(
        default=None, description="The part, zone or region that is lost. Not for any_zone."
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


def _relies_on(graph: Graph) -> list[str]:
    facts = len(graph.nodes) + 2 * len(graph.connections)
    guessed = sum(node.evidence.status == "inferred" for node in graph.nodes) + sum(
        (link.evidence.status == "inferred") + (link.kind_status == "inferred")
        for link in graph.connections
    )
    return [
        f"{guessed} of {facts} facts in the design were guessed, not read or stated.",
        "Links that were not read, such as network rules and permissions, cannot be checked.",
    ]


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
        path = []
        current: str | None = node_id
        while current is not None:
            path.append(current)
            current = self.parents[current]
        return path[::-1]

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
        return [
            Missing(
                link_id=self.unknown_link(target),
                fact=f"What this link means is not known. If it carries requests or a need, "
                f"{target} can be reached.",
            )
            for target in sorted(set(targets) & self.possible)
        ]


def _check_reach(graph: Graph, promise: NeverReaches | OnlyWithApproval) -> PromiseAnswer:
    avoid: set[str] = set()
    if promise.kind == "only_with_approval":
        avoid = {node.id for node in graph.nodes if node.kind == APPROVAL}
    reach = _Reach(graph, promise.sources, avoid)
    answer = PromiseAnswer(id=promise.id, kind=promise.kind, answer="holds")
    if (hit := reach.nearest(promise.targets)) is not None:
        answer.answer = "broken"
        answer.ways = [_way(reach.path(hit))]
        return answer
    if missing := reach.missing(promise.targets):
        answer.answer = "cannot_tell"
        answer.missing = missing
        return answer
    answer.checked_parts, answer.checked_ways = reach.counts()
    answer.relies_on = _relies_on(graph)
    return answer


def _check_carries_out(graph: Graph, promise: NeverCarriesOut) -> PromiseAnswer:
    answer = PromiseAnswer(id=promise.id, kind=promise.kind, answer="holds")
    best: tuple[int, list[str], list[str]] | None = None
    missing: list[Missing] = []
    parts = ways = 0
    for source in sorted(set(promise.sources)):
        reach = _Reach(graph, [source])
        data, exit_ = reach.nearest(promise.data), reach.nearest(promise.exits)
        if data is not None and exit_ is not None:
            to_data, to_exit = reach.path(data), reach.path(exit_)
            if best is None or len(to_data) + len(to_exit) < best[0]:
                best = (len(to_data) + len(to_exit), to_data, to_exit)
            continue
        maybe_data = data is not None or bool(reach.possible & set(promise.data))
        maybe_exit = exit_ is not None or bool(reach.possible & set(promise.exits))
        if maybe_data and maybe_exit and not missing:
            missing = reach.missing([*promise.data, *promise.exits])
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
        answer.relies_on = _relies_on(graph)
    return answer


def _location_known(node: Node, loss: Failure) -> bool:
    if loss.type == "zone":
        return bool(_zones(node))
    if loss.type == "region":
        return node.region is not None and region_of(node.provider, node.region) is not None
    return True


def _check_keeps_working(
    graph: Graph, promise: KeepsWorking, cache: dict[tuple[str, ...], FailureResult]
) -> PromiseAnswer:
    nodes = {node.id: node for node in graph.nodes}
    outgoing: dict[str, list[Connection]] = {}
    for link in sorted(graph.connections, key=lambda link: link.id):
        outgoing.setdefault(link.source, []).append(link)
    extra: set[str] = set()
    if promise.loss.type == "any_zone":
        zones = sorted({zone for n in graph.nodes if n.provider != "azure" for zone in _zones(n)})
        if not zones:
            raise ValueError(f"Promise {promise.id}: the design has no zone to lose.")
        if len(zones) > MAX_ANY_ZONES:
            raise ValueError(
                f"Promise {promise.id}: any_zone can lose at most {MAX_ANY_ZONES} zones one at "
                f"a time; this design has {len(zones)}. Name one zone instead."
            )
        losses = [Failure(type="zone", value=zone) for zone in zones]
        # One Azure zone can be named only with its region, so it is not lost here.
        extra = {n.id for n in graph.nodes if n.provider == "azure" and len(set(n.zones)) == 1}
    else:
        value = promise.loss.value or ""
        if promise.loss.type == "node" and value not in nodes:
            raise ValueError(
                f"Promise {promise.id}: part {promise.loss.value} is not in the design."
            )
        losses = [Failure(type=promise.loss.type, value=value)]

    def run(loss: Failure, also_lost: frozenset[str] = frozenset()) -> FailureResult:
        key = (loss.type, loss.value, *sorted(also_lost))
        if key not in cache:
            cache[key] = analyze_failure(graph, loss, also_lost=also_lost)
        return cache[key]

    broken: tuple[int, Failure, str, list[str], Literal["failed", "unreachable"]] | None = None
    missing: dict[tuple[str | None, str | None], Missing] = {}
    weakened: set[str] = set()
    for loss in losses:
        result = run(loss)
        effects = {effect.node_id: effect for effect in result.affected}
        doubtful = set(result.unknown)
        worst = run(loss, frozenset(doubtful | extra)) if doubtful | extra else result
        worst_effects = {effect.node_id: effect for effect in worst.affected}
        for part in promise.parts:
            effect = effects.get(part)
            if effect is not None and effect.status in {"failed", "unreachable"}:
                status: Literal["failed", "unreachable"] = (
                    "failed" if effect.status == "failed" else "unreachable"
                )
                candidate = (len(effect.path), loss, part, effect.path, status)
                if broken is None or candidate[0] < broken[0]:
                    broken = candidate
                continue
            if broken is not None:
                continue
            if part in doubtful:
                item = _doubt(part, loss, nodes, outgoing, effects, doubtful)
            elif (bad := worst_effects.get(part)) and bad.status in {"failed", "unreachable"}:
                cause = next((n for n in bad.path if n in doubtful | extra), bad.path[0])
                item = _doubt(cause, loss, nodes, outgoing, effects, doubtful, azure=cause in extra)
            else:
                if effect is not None:
                    weakened.add(part)
                continue
            missing.setdefault((item.link_id, item.node_id), item)

    answer = PromiseAnswer(id=promise.id, kind=promise.kind, answer="holds")
    if broken is not None:
        answer.answer = "broken"
        answer.lost, answer.ways, answer.status = broken[1], [_way(broken[3])], broken[4]
    elif missing:
        answer.answer = "cannot_tell"
        answer.missing = sorted(missing.values(), key=lambda m: (m.link_id or "", m.node_id or ""))
    else:
        answer.checked_parts = len(graph.nodes) * len(losses)
        answer.checked_ways = len(graph.connections) * len(losses)
        answer.relies_on = [
            *_relies_on(graph),
            *(
                ["Losing one Azure zone is not tested, because an Azure zone needs its region."]
                if promise.loss.type == "any_zone"
                and any(n.provider == "azure" and n.zones for n in graph.nodes)
                else []
            ),
        ]
        answer.weakened = sorted(weakened)
    return answer


def _doubt(
    part: str,
    loss: Failure,
    nodes: Mapping[str, Node],
    outgoing: Mapping[str, list[Connection]],
    effects: Mapping[str, Effect],
    doubtful: set[str],
    azure: bool = False,
) -> Missing:
    """Name the missing fact that leaves the fate of ``part`` open."""
    if azure:
        return Missing(
            node_id=part,
            fact="Losing one Azure zone cannot be tested yet, because an Azure zone needs "
            "its region.",
        )
    if not _location_known(nodes[part], loss):
        place = "zone" if loss.type == "zone" else "region"
        return Missing(node_id=part, fact=f"The {place} of this part is not known.")
    # A part that relies, through a link of unknown meaning, on a part that is affected.
    seen = {part}
    pending = deque([part])
    while pending:
        current = pending.popleft()
        for link in outgoing.get(current, []):
            target = link.target
            if link.kind == "unknown" and target in effects:
                return Missing(
                    link_id=link.id,
                    fact=f"What this link means is not known. If {current} needs {target}, "
                    "it may stop.",
                )
            if target in doubtful and target not in seen:
                seen.add(target)
                pending.append(target)
    return Missing(node_id=part, fact="It is not known whether this part keeps working.")


def _check_ids(graph: Graph, promises: list[Promise]) -> None:
    nodes = {node.id for node in graph.nodes}
    seen: set[str] = set()
    for promise in promises:
        if promise.id in seen:
            raise ValueError(f"Two promises have the ID {promise.id}.")
        seen.add(promise.id)
        if isinstance(promise, KeepsWorking):
            groups = [promise.parts]
        elif isinstance(promise, NeverCarriesOut):
            groups = [promise.sources, promise.data, promise.exits]
        else:
            groups = [promise.sources, promise.targets]
        for group in groups:
            for part in group:
                if part not in nodes:
                    raise ValueError(f"Promise {promise.id}: part {part} is not in the design.")
        if len(groups) > 1 and (same := set(groups[0]) & set().union(*groups[1:])):
            raise ValueError(
                f"Promise {promise.id}: {min(same)} cannot be both a source and a target."
            )


def check_promises(graph: Graph, promises: list[Promise]) -> PromiseResult:
    """Answer each promise with holds, broken or cannot tell, by code only."""
    _check_ids(graph, promises)
    cache: dict[tuple[str, ...], FailureResult] = {}
    answers = []
    for promise in promises:
        if isinstance(promise, KeepsWorking):
            answers.append(_check_keeps_working(graph, promise, cache))
        elif isinstance(promise, NeverCarriesOut):
            answers.append(_check_carries_out(graph, promise))
        else:
            answers.append(_check_reach(graph, promise))
    return PromiseResult(answers=answers)


@router.post("/check", response_model=PromiseResult)
def check(request: PromiseRequest) -> PromiseResult:
    """Check 1 to 20 promises on a design."""
    try:
        return check_promises(request.graph, request.promises)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
