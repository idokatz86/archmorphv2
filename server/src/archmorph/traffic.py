from collections import defaultdict, deque
from math import isfinite
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from archmorph.catalog import AZURE_APPLICATION_GATEWAY, resolve_terraform_type
from archmorph.graph import Graph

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
    scaling_mode: ScalingMode
    note: str
    status: TrafficStatus
    buffer_warning: str | None = None
    possible_receivers: list[PossibleReceiver] = Field(default_factory=list)


class TrafficResult(BaseModel):
    multiplier: float
    assumption: str
    affected: list[TrafficEffect]


def analyze_traffic(graph: Graph, node_id: str, multiplier: float) -> TrafficResult:
    if not isfinite(multiplier) or not 1 < multiplier <= 1000:
        raise ValueError("multiplier must be greater than 1 and at most 1000")
    nodes = {node.id: node for node in graph.nodes}
    if node_id not in nodes:
        raise ValueError("node_id does not match any node")

    dependencies: dict[str, list[str]] = defaultdict(list)
    dependents: dict[str, list[str]] = defaultdict(list)
    for connection in graph.connections:
        dependencies[connection.source].append(connection.target)
        dependents[connection.target].append(connection.source)
    for targets in dependencies.values():
        targets.sort()
    dependents = {target: sorted(set(sources)) for target, sources in dependents.items()}

    parents: dict[str, str | None] = {node_id: None}
    pending = deque([node_id])
    while pending:
        current = pending.popleft()
        for target in dependencies[current]:
            if target not in parents:
                parents[target] = current
                pending.append(target)

    affected = []
    crosses_buffer: dict[str, bool] = {}
    for current in parents:
        path = []
        ancestor: str | None = current
        while ancestor is not None:
            path.append(ancestor)
            ancestor = parents[ancestor]
        path.reverse()
        kind = nodes[current].kind
        match = resolve_terraform_type(kind)
        application_gateway = kind == AZURE_APPLICATION_GATEWAY
        if match:
            capability, cloud = match
            scaling = capability.services[cloud].scaling
            mode: ScalingMode = scaling.mode
            note = scaling.note
            if kind == "aws_db_instance":
                mode = "fixed"
                note = "Provisioned RDS compute is fixed by instance class."
        else:
            mode = "unknown"
            note = (
                "Azure Application Gateway is an HTTP load balancer. Check the SKU and "
                "whether autoscaling or manual capacity is configured."
                if application_gateway
                else "Service type is not in the catalog."
            )
        parent = parents[current]
        possible_receivers = (
            [
                PossibleReceiver(node_id=source, depends_on=current)
                for source in dependents.get(current, [])
                if source not in parents
            ]
            if application_gateway or (match and match[0].name in POSSIBLE_RECEIVER_CAPABILITIES)
            else []
        )
        crosses_buffer[current] = (parent is not None and crosses_buffer[parent]) or (
            match is not None and match[0].name in BUFFERS
        )
        affected.append(
            TrafficEffect(
                node_id=current,
                path=path,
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
            "know about caching, batching or queues. Scaling notes use the catalog and known "
            "resource types; check the actual configuration. Possible receivers may also receive "
            "the load; run the test again starting at one of them. The graph cannot distinguish "
            "producers from consumers."
        ),
        affected=affected,
    )


@router.post("/traffic")
def traffic(request: TrafficRequest) -> TrafficResult:
    try:
        return analyze_traffic(request.graph, request.node_id, request.multiplier)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
