from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from archmorph.catalog import Cloud, resolve_terraform_type
from archmorph.graph import MAX_SOURCE_LENGTH, Evidence, Graph, SettingName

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
    settings_to_set: list[SettingName] = Field(
        default_factory=list,
        description="Settings the part had that are not copied to the new cloud. "
        "Set them again there.",
    )


class MorphReport(BaseModel):
    entries: list[MorphEntry]
    totals: dict[Verdict, int]


class MorphResult(BaseModel):
    graph: Graph
    report: MorphReport


def _provenance(node_id: str, name: str, kind: str, capability: str) -> str:
    """Say where a moved part came from, shortening the name so it fits the source limit."""

    def text(shown: str) -> str:
        return f"Node {node_id} ({shown}; {kind}); catalog capability {capability}"

    full = text(name)
    if len(full) <= MAX_SOURCE_LENGTH:
        return full
    return text(name[: max(MAX_SOURCE_LENGTH - len(text("")) - 1, 0)] + "\u2026")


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
        match = resolve_terraform_type(original_kind)
        verdict: Verdict
        differences: list[str] = []
        location_required = False
        settings_to_set: list[SettingName] = []

        if node.provider == target_cloud:
            verdict = "unchanged"
        elif match is None:
            verdict = "unsupported"
        elif match[1] == target_cloud:
            verdict = "unchanged"
        else:
            capability, source_cloud = match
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
            settings_to_set = sorted({setting.name for setting in node.settings or []})
            node.settings = None
            node.evidence = Evidence(
                source=_provenance(node.id, node.name, original_kind, capability.name),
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
                settings_to_set=settings_to_set,
            )
        )
        totals[verdict] += 1

    return MorphResult(graph=result, report=MorphReport(entries=entries, totals=totals))


@router.post("/cloud")
def cloud_morph_endpoint(request: MorphRequest) -> MorphResult:
    return morph_cloud(request.graph, request.target_cloud)
