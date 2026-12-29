from collections import defaultdict
from math import isfinite
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from archmorph.catalog import resolve_terraform_type
from archmorph.graph import Graph, follow_requests, parent_path, path_shortened_field

router = APIRouter(prefix="/api/stress", tags=["stress"])

ScalingMode = Literal["automatic", "configured", "fixed", "not_applicable", "unknown"]
TrafficStatus = Literal[
    "check_limits", "needs_configuration", "likely_bottleneck", "not_affected", "unknown"
]

STATUSES: dict[ScalingMode, TrafficStatus] = {
    "automatic": "check_limits",
    "configured": "needs_configuration",
    "fixed": "likely_bottleneck",
    "not_applicable": "not_affected",
    "unknown": "unknown",
}
BUFFERS = {"queue", "publish_subscribe_topic", "event_stream"}
POSSIBLE_RECEIVER_CAPABILITIES = {
    "load_balancer",
    "cdn",
    "api_gateway",
    "queue",
    "publish_subscribe_topic",
    "event_stream",
}


class TrafficRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: Graph
    node_id: str
    multiplier: float = Field(strict=True)


class PossibleReceiver(BaseModel):
    node_id: str
    depends_on: str


class TrafficEffect(BaseModel):
    node_id: str
    path: list[str]
    path_shortened: bool = path_shortened_field()
    scaling_mode: ScalingMode
    note: str
    status: TrafficStatus
    buffer_warning: str | None = None
    possible_receivers: list[PossibleReceiver] = Field(default_factory=list)


class TrafficResult(BaseModel):
    """``possible`` holds the sorted IDs of parts reached only through a link of unknown
    meaning. They are not in ``affected``."""

    multiplier: float
    assumption: str
    affected: list[TrafficEffect]
    possible: list[str]


def analyze_traffic(graph: Graph, node_id: str, multiplier: float) -> TrafficResult:
    if not isfinite(multiplier) or not 1 < multiplier <= 1000:
        raise ValueError("multiplier must be greater than 1 and at most 1000")
    nodes = {node.id: node for node in graph.nodes}
    if node_id not in nodes:
        raise ValueError("node_id does not match any node")

    parents, possible = follow_requests(graph, node_id)
    # A part that sends requests somewhere says where. Otherwise a part that needs it may
    # also receive its traffic.
    senders = {link.source for link in graph.connections if link.kind == "sends_to"}
    dependents: dict[str, set[str]] = defaultdict(set)
    for link in graph.connections:
        if link.kind == "needs" and link.target not in senders:
            dependents[link.target].add(link.source)

    affected = []
    crosses_buffer: dict[str, bool] = {}
    for current in parents:
        path, shortened = parent_path(current, parents)
        match = resolve_terraform_type(nodes[current].kind)
        if match:
            capability, cloud = match
            scaling = capability.services[cloud].scaling
            mode: ScalingMode = scaling.mode
            note = scaling.note
        else:
            mode = "unknown"
            note = "Service type is not in the catalog."
        parent = parents[current]
        possible_receivers = (
            [
                PossibleReceiver(node_id=source, depends_on=current)
                for source in sorted(dependents.get(current, ()))
                if source not in parents
            ]
            if match and match[0].name in POSSIBLE_RECEIVER_CAPABILITIES
            else []
        )
        crosses_buffer[current] = (parent is not None and crosses_buffer[parent]) or (
            match is not None and match[0].name in BUFFERS
        )
        affected.append(
            TrafficEffect(
                node_id=current,
                path=path,
                path_shortened=shortened,
                scaling_mode=mode,
                note=note,
                status=STATUSES[mode],
                buffer_warning=(
                    "A queue, topic or stream can absorb a peak, but not lasting growth."
                    if crosses_buffer[current]
                    else None
                ),
                possible_receivers=possible_receivers,
            )
        )
    affected.sort(key=lambda effect: (effect.status != "likely_bottleneck", effect.node_id))
    return TrafficResult(
        multiplier=multiplier,
        assumption=(
            "The multiplier is passed on unchanged as a worst case because the graph does not "
            "know about caching, batching or queues. Scaling notes describe the catalog's main "
            "Terraform type; other types may differ. Growth follows requests and needs, not "
            "placement such as a subnet or a network. Where the design does not say where a "
            "part sends its requests, the graph cannot distinguish producers from consumers, "
            "so possible receivers may also receive the load; run the test again starting at "
            "one of them. Parts behind a link of unknown meaning are listed separately."
        ),
        affected=affected,
        possible=possible,
    )


@router.post("/traffic")
def traffic(request: TrafficRequest) -> TrafficResult:
    try:
        return analyze_traffic(request.graph, request.node_id, request.multiplier)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
