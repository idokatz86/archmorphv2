from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from archmorph.catalog import Cloud, lookup_terraform_type
from archmorph.graph import Evidence, Graph

router = APIRouter(prefix="/api/morph", tags=["morph"])

Verdict = Literal["unchanged", "equivalent", "works_with_changes", "unsupported"]


class MorphRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: Graph
    target_cloud: Cloud


class MorphEntry(BaseModel):
    node_id: str
    original_kind: str
    new_kind: str
    verdict: Verdict
    differences: list[str]
    location_required: bool


class MorphReport(BaseModel):
    entries: list[MorphEntry]
    totals: dict[Verdict, int]


class MorphResult(BaseModel):
    graph: Graph
    report: MorphReport


def morph_cloud(graph: Graph, target_cloud: Cloud) -> MorphResult:
    result = graph.model_copy(deep=True)
    entries: list[MorphEntry] = []
    totals: dict[Verdict, int] = {
        "unchanged": 0,
        "equivalent": 0,
        "works_with_changes": 0,
        "unsupported": 0,
    }

    for node in result.nodes:
        original_kind = node.kind
        capability = lookup_terraform_type(original_kind)
        verdict: Verdict
        differences: list[str] = []
        location_required = False

        if node.provider == target_cloud:
            verdict = "unchanged"
        elif capability is None:
            verdict = "unsupported"
        elif capability.services[target_cloud].terraform_type == original_kind:
            verdict = "unchanged"
        else:
            source_cloud = next(
                (
                    cloud
                    for cloud, service in capability.services.items()
                    if original_kind == service.terraform_type
                    or original_kind in service.other_types
                ),
                node.provider,
            )
            comparison = next(
                item
                for item in capability.comparisons
                if set(item.clouds) == {source_cloud, target_cloud}
            )
            verdict = comparison.verdict
            differences = list(comparison.differences)
            node.kind = capability.services[target_cloud].terraform_type
            node.provider = target_cloud
            node.region = None
            node.zones = []
            node.evidence = Evidence(
                source=f"Node {node.id} ({node.name}; {original_kind}); "
                f"catalog capability {capability.name}",
                status="inferred",
            )
            location_required = True

        entries.append(
            MorphEntry(
                node_id=node.id,
                original_kind=original_kind,
                new_kind=node.kind,
                verdict=verdict,
                differences=differences,
                location_required=location_required,
            )
        )
        totals[verdict] += 1

    return MorphResult(graph=result, report=MorphReport(entries=entries, totals=totals))


@router.post("/cloud")
def cloud_morph_endpoint(request: MorphRequest) -> MorphResult:
    return morph_cloud(request.graph, request.target_cloud)
