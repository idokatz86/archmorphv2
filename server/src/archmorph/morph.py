from typing import Literal, cast

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from archmorph.catalog import (
    Cloud,
    ServiceSet,
    catalog,
    find_engine,
    helper_note,
    resolve_terraform_type,
)
from archmorph.graph import (
    MAX_SOURCE_LENGTH,
    Evidence,
    Graph,
    Node,
    Setting,
    SettingName,
)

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
    goes_with: str | None = Field(
        default=None,
        description="Set for an unsupported part that is only a piece of another one, such as a "
        "listener. It needs no decision of its own.",
    )
    sources: list[str] = Field(
        default_factory=list, description="The vendor pages that the differences come from."
    )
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


# These types can only be one engine, so the file does not name it.
_ENGINE_OF_TYPE = {
    "azurerm_postgresql_flexible_server": "postgres",
    "azurerm_mysql_flexible_server": "mysql",
}


def written_engine(node: Node) -> str | None:
    """Return the database engine as the file names it, or None when it is not known."""
    if node.kind in _ENGINE_OF_TYPE:
        return _ENGINE_OF_TYPE[node.kind]
    values = {setting.name: setting.value for setting in node.settings or []}
    value = values.get("engine")
    if value is None and node.kind == "google_sql_database_instance":
        value = values.get("engine_version")  # Google names both in one, such as MYSQL_8_0.
    return value if isinstance(value, str) else None


def engine_is_missing(node: Node) -> bool:
    """True for a database whose engine nobody recorded, so that the app assumes PostgreSQL."""
    match = resolve_terraform_type(node.kind)
    is_database = match is not None and match[0].name == "postgresql_database"
    return is_database and written_engine(node) is None


def product_name(node: Node) -> str | None:
    """Name the product of a part as the app shows it, or return None when it is not known."""
    for product in catalog.products:
        if node.kind in product.terraform_types:
            return product.name
    match = resolve_terraform_type(node.kind)
    if match is None:
        own = next((own for own in catalog.own_types if own.terraform_type == node.kind), None)
        return own.products.get(cast(Cloud, node.provider), own.name) if own else None
    capability, cloud = match
    written = written_engine(node)
    if capability.name != "postgresql_database" or not written or cloud == "azure":
        return capability.services[cloud].name
    engine = find_engine(written)
    if engine and cloud in engine.products:
        return engine.products[cloud].name
    return f"{catalog.databases.products[cloud]} ({written[:40]})"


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
        sources: list[str] = []
        location_required = False
        settings_to_set: list[SettingName] = []
        is_database = match is not None and match[0].name == "postgresql_database"
        written = written_engine(node) if is_database else None
        engine = find_engine(written) if written else None

        if node.provider == target_cloud:
            verdict = "unchanged"
        elif match is None:
            verdict = "unsupported"
        elif match[1] == target_cloud:
            verdict = "unchanged"
        elif written and (engine is None or engine.moves_as is None):
            verdict = "unsupported"
            shown = engine.name if engine else f'"{written[:40]}"'
            differences = [
                f"This database runs {shown}, which cannot be moved to another cloud here yet."
            ]
        else:
            capability, source_cloud = match
            family: ServiceSet = capability
            family_name = str(capability.name)
            if engine and engine.moves_as == "mysql":
                family = catalog.databases.mysql
                family_name = "mysql_database"
            comparison = next(
                item
                for item in family.comparisons
                if set(item.clouds) == {source_cloud, target_cloud}
            )
            verdict = comparison.verdict
            differences = list(comparison.differences)
            sources = [str(source) for source in comparison.sources]
            if engine and engine.difference:
                differences.insert(0, engine.difference)
                sources.extend([str(engine.source)] if engine.source else [])
            elif is_database and not written:
                differences.insert(0, catalog.databases.unknown_engine)
            node.kind = family.services[target_cloud].terraform_type
            node.provider = target_cloud
            node.region = None
            node.zones = []
            to_set = {setting.name for setting in node.settings or []}
            node.settings = None
            source = _provenance(node.id, node.name, original_kind, family_name)
            node.evidence = Evidence(source=source, status="inferred")
            if node.kind in _ENGINE_OF_TYPE:
                to_set.discard("engine")
            elif engine and engine.moves_as:
                to_set.add("engine")
                node.settings = [Setting(name="engine", value=engine.moves_as, source=source)]
            settings_to_set = sorted(to_set)
            location_required = True

        entries.append(
            MorphEntry(
                node_id=node.id,
                original_kind=original_kind,
                new_kind=node.kind,
                verdict=verdict,
                differences=differences,
                goes_with=helper_note(original_kind) if verdict == "unsupported" else None,
                sources=sources,
                location_required=location_required,
                settings_to_set=settings_to_set,
            )
        )
        totals[verdict] += 1

    return MorphResult(graph=result, report=MorphReport(entries=entries, totals=totals))


@router.post("/cloud")
def cloud_morph_endpoint(request: MorphRequest) -> MorphResult:
    return morph_cloud(request.graph, request.target_cloud)
