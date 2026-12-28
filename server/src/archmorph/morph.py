from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from archmorph.catalog import AZURE_APPLICATION_GATEWAY, Cloud, resolve_terraform_type
from archmorph.graph import Evidence, Graph

router = APIRouter(prefix="/api/morph", tags=["morph"])

Verdict = Literal["unchanged", "equivalent", "works_with_changes", "unsupported"]
_EARLIER_CDN_ASSUMPTION = (
    "An earlier match assumes Cloud CDN is enabled on a supported Google Cloud load balancer "
    "backend; verify enable_cdn before using that match."
)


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
        match = resolve_terraform_type(original_kind)
        verdict: Verdict
        differences: list[str] = []
        location_required = False
        _, marker, observed_setting = node.evidence.source.rpartition("; Terraform ")
        setting = observed_setting if marker and node.evidence.status == "observed" else ""
        aws_to_azure_lb = original_kind in {"aws_lb", "aws_alb"} and target_cloud == "azure"

        if node.provider == target_cloud:
            verdict = "unchanged"
        elif match is None:
            verdict = "unsupported"
        elif match[1] == target_cloud:
            verdict = "unchanged"
        elif original_kind == "google_compute_backend_service" and setting == "enable_cdn=false":
            verdict = "unsupported"
            differences = ["Cloud CDN is disabled on this backend, so it has no CDN match."]
        elif aws_to_azure_lb and setting == "load_balancer_type=gateway":
            verdict = "unsupported"
            differences = ["Azure Load Balancer does not replace AWS Gateway Load Balancer."]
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
            if aws_to_azure_lb and setting == "load_balancer_type=application":
                node.kind = AZURE_APPLICATION_GATEWAY
                differences[0] = (
                    "An AWS Application Load Balancer routes HTTP/HTTPS at layer 7; "
                    "Azure Application Gateway is the closer regional HTTP match. "
                    "Azure Load Balancer operates at layer 4 and cannot route by HTTP host or path."
                )
            elif aws_to_azure_lb and setting == "load_balancer_type=network":
                differences[0] = (
                    "AWS Network Load Balancer and Azure Load Balancer both support inbound "
                    "layer 4. Check listener protocols, TLS termination and health probes."
                )
            node.provider = target_cloud
            node.region = None
            node.zones = []
            source = (
                f"Node {node.id} ({node.name}; {original_kind}); "
                f"catalog capability {capability.name}"
            )
            cdn_caveat = capability.name == "cdn" and "gcp" in (source_cloud, target_cloud)
            if capability.name == "cdn" and not cdn_caveat and node.evidence.status == "inferred":
                if node.evidence.source.startswith(
                    (
                        "First difference: This match assumes Cloud CDN is enabled ",
                        f"First difference: {_EARLIER_CDN_ASSUMPTION}",
                    )
                ):
                    differences.insert(0, _EARLIER_CDN_ASSUMPTION)
                    cdn_caveat = True
            if capability.name == "postgresql_database" or cdn_caveat:
                source = f"First difference: {differences[0]} {source}"
            node.evidence = Evidence(source=source, status="inferred")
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
