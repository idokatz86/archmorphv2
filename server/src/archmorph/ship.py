import html
import json
import re
import sys
import unicodedata
from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from archmorph.catalog import Cloud, catalog, resolve_terraform_type
from archmorph.graph import Graph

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


def _unsafe_ranges() -> str:
    """Return a regex class of control, format, unassigned and line or paragraph separators."""
    ranges: list[str] = []
    start: int | None = None
    for code in range(sys.maxunicode + 2):
        char = chr(code) if code <= sys.maxunicode else ""
        unsafe = bool(char) and (unicodedata.category(char)[0] == "C" or char in "\u2028\u2029")
        if unsafe and start is None:
            start = code
        elif not unsafe and start is not None:
            first, last = re.escape(chr(start)), re.escape(chr(code - 1))
            ranges.append(first if start == code - 1 else f"{first}-{last}")
            start = None
    return "".join(ranges)


_UNSAFE = re.compile(f"[{_unsafe_ranges()}]+")
_MARKDOWN = re.compile(r"([\\`*_{}\[\]()#+.!|~])")


def visible(value: str) -> str:
    """Write hidden characters, such as those that turn the text around, as their code."""
    if value.isprintable():
        return value
    return _UNSAFE.sub(lambda match: json.dumps(match.group(), ensure_ascii=True)[1:-1], value)


def _markdown(value: str) -> str:
    return _MARKDOWN.sub(r"\\\1", html.escape(visible(value), quote=False))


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
    own_names = {own.terraform_type: own.name for own in catalog.own_types}
    product_clouds = {
        kind: item.cloud for item in catalog.products for kind in item.terraform_types
    }

    for node in nodes:
        match = resolve_terraform_type(node.kind)
        details = (
            f"ID: {_markdown(node.id)}; name: {_markdown(node.name)}; "
            f"kind: {_markdown(node.kind)}; provider: {_markdown(node.provider)}; "
            f"region: {_markdown(node.region) if node.region is not None else 'not provided'}; "
            f"zones: {', '.join(_markdown(zone) for zone in node.zones) or 'not provided'}"
        )
        evidence = f"{node.evidence.status}, source: {_markdown(node.evidence.source)}"
        decisions.append(f"- Node: {details}. Evidence: {evidence}.")

        if node.kind in own_names:
            unsupported.append(f"- {_markdown(node.id)}: {own_names[node.kind]}")
            open_decisions.append(
                f"- TODO: agree who provides {_markdown(node.id)}. It is not in main.tf."
            )
            continue
        cloud = match[1] if match else product_clouds.get(node.kind)
        if cloud is None:
            unsupported.append(f"- {_markdown(node.id)}: {_markdown(node.kind)}")
            open_decisions.append(f"- TODO: choose a supported resource for {_markdown(node.id)}.")
            continue

        providers.add(cloud)
        if match and match[0].name == "postgresql_database" and node.evidence.status == "inferred":
            engines = [s.value for s in node.settings or [] if s.name == "engine"]
            is_mysql = node.kind == "azurerm_mysql_flexible_server" or "mysql" in engines
            open_decisions.append(
                f"- TODO: check that {_markdown(node.id)} really is "
                f"{'MySQL' if is_mysql else 'PostgreSQL'}. This was inferred. "
                "Other engines do not match."
            )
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
                *(
                    [f"# Why: {visible(node.evidence.source)}"]
                    if node.evidence.status == "proposed"
                    else []
                ),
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
        if connection.rights is not None:
            for right in connection.rights:
                evidence = json.dumps(right.evidence.source, ensure_ascii=True)
                main.append(f"#   may {right.name}, from {evidence}")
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
