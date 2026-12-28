import html
import json
import re
import unicodedata
from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from archmorph.catalog import AZURE_APPLICATION_GATEWAY, Cloud, resolve_terraform_type
from archmorph.graph import Graph, Node

router = APIRouter(prefix="/api/ship", tags=["ship"])

PROVIDERS: dict[Cloud, tuple[str, str]] = {
    "aws": ("aws", "6"),
    "azure": ("azurerm", "5"),
    "gcp": ("google", "8"),
}


class ShipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: Graph


class ShipResult(BaseModel):
    files: dict[str, str]
    validated: bool = False
    message: str = "Terraform is a starting point and has not been checked by Terraform."


def _markdown(value: str) -> str:
    safe = "".join(
        json.dumps(char, ensure_ascii=True)[1:-1]
        if unicodedata.category(char).startswith("C") or char in "\u2028\u2029"
        else char
        for char in value
    )
    return re.sub(r"([\\`*_{}\[\]()#+.!|~])", r"\\\1", html.escape(safe, quote=False))


def _decision_source(node: Node) -> str:
    source = node.evidence.source
    if node.evidence.status != "inferred" or not source.startswith("Node "):
        return source
    # Older morphs only saved the original type and capability in their evidence.
    original, _, capability_name = source.rpartition("; catalog capability ")
    if capability_name not in {"postgresql_database", "cdn"} or not original.endswith(")"):
        return source
    original_kind = original[:-1].rpartition("; ")[2]
    old = resolve_terraform_type(original_kind)
    new = resolve_terraform_type(node.kind)
    if old is None or new is None or old[0] != new[0] or old[0].name != capability_name:
        return source
    capability, old_cloud = old
    new_cloud = new[1]
    if old_cloud == new_cloud or (capability_name == "cdn" and "gcp" not in {old_cloud, new_cloud}):
        return source
    first = next(
        entry.differences[0]
        for entry in capability.comparisons
        if set(entry.clouds) == {old_cloud, new_cloud}
    )
    return f"First difference: {first} {source}"


def ship_graph(graph: Graph) -> ShipResult:
    nodes = sorted(graph.nodes, key=lambda node: node.id)
    connections = sorted(graph.connections, key=lambda connection: connection.id)
    main = [
        "# Terraform starting point. TODO: configure providers and resource settings.",
        "# Graph locations are recorded in decision.md but are not configured here.",
    ]
    decisions = [
        "# Decision record",
        "",
        f"Date: {date.today().isoformat()}",
        "",
        "Terraform is a starting point and has not been checked by Terraform.",
        "",
        "## Design and evidence",
        "",
    ]
    unsupported: list[str] = []
    open_decisions: list[str] = []
    names: set[str] = set()
    next_suffix: dict[str, int] = {}
    providers: set[Cloud] = set()

    for node in nodes:
        match = resolve_terraform_type(node.kind)
        details = (
            f"ID: {_markdown(node.id)}; name: {_markdown(node.name)}; "
            f"kind: {_markdown(node.kind)}; provider: {_markdown(node.provider)}; "
            f"region: {_markdown(node.region) if node.region is not None else 'not provided'}; "
            f"zones: {', '.join(_markdown(zone) for zone in node.zones) or 'not provided'}"
        )
        evidence = f"{node.evidence.status}, source: {_markdown(_decision_source(node))}"
        decisions.append(f"- Node: {details}. Evidence: {evidence}.")

        if match is None and node.kind != AZURE_APPLICATION_GATEWAY:
            unsupported.append(f"- {_markdown(node.id)}: {_markdown(node.kind)}")
            open_decisions.append(f"- TODO: choose a supported resource for {_markdown(node.id)}.")
            continue

        cloud: Cloud = match[1] if match is not None else "azure"
        providers.add(cloud)
        if node.provider != cloud:
            open_decisions.append(
                f"- TODO: reconcile provider for {_markdown(node.id)} "
                f"(graph: {_markdown(node.provider)}; resource type: {cloud})."
            )
        base = "r_" + (re.sub(r"[^a-zA-Z0-9_]+", "_", node.name).strip("_") or "resource")
        name = base
        suffix = next_suffix.get(base, 2)
        while name in names:
            name = f"{base}_{suffix}"
            suffix += 1
        next_suffix[base] = suffix
        names.add(name)
        main.extend(
            [
                "",
                f"# Node ID: {json.dumps(node.id, ensure_ascii=True)}",
                f'resource "{node.kind}" "{name}" {{',
                "  # TODO: add required resource settings and configure location.",
                "}",
            ]
        )
        open_decisions.append(
            f"- TODO: configure required settings and location for {_markdown(node.id)}."
        )

    for connection in connections:
        source = json.dumps(connection.source, ensure_ascii=True)
        target = json.dumps(connection.target, ensure_ascii=True)
        main.append(f"# {source} depends on {target}")
        decisions.append(
            f"- Connection {_markdown(connection.id)}: {_markdown(connection.source)} "
            f"depends on {_markdown(connection.target)}. Evidence: "
            f"{connection.evidence.status}, source: {_markdown(connection.evidence.source)}."
        )

    decisions.extend(
        [
            "",
            "## Unsupported nodes",
            "",
            *(unsupported or ["- None."]),
            "",
            "## Open decisions",
            "",
            *(open_decisions or ["- None recorded."]),
        ]
    )
    versions = [
        "terraform {",
        '  required_version = ">= 1.0, < 2.0"',
        "  required_providers {",
    ]
    for cloud in sorted(providers, key=lambda cloud: PROVIDERS[cloud][0]):
        provider, major = PROVIDERS[cloud]
        versions.extend(
            [
                f"    {provider} = {{",
                f'      source = "hashicorp/{provider}"',
                f'      version = "~> {major}.0"',
                "    }",
            ]
        )
    versions.extend(["  }", "}"])
    return ShipResult(
        files={
            "main.tf": "\n".join(main) + "\n",
            "versions.tf": "\n".join(versions) + "\n",
            "decision.md": "\n".join(decisions) + "\n",
        }
    )


@router.post("")
def ship(request: ShipRequest) -> ShipResult:
    return ship_graph(request.graph)
