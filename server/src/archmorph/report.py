"""Write a decision report: one HTML file without scripts or downloads that opens anywhere.

Everything in it is calculated here from the design, and every claim has a numbered source.
"""

import html
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from datetime import date
from ipaddress import ip_network
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from archmorph.catalog import Cloud, catalog, helper_note, lookup_terraform_type
from archmorph.design import DesignNotes
from archmorph.graph import Connection, Graph, Node
from archmorph.morph import MorphEntry, engine_is_missing, morph_cloud, product_name
from archmorph.report_picture import OTHER_AREA, picture
from archmorph.ship import visible
from archmorph.stress import Effect, Failure, FailureResult, analyze_failure

router = APIRouter(prefix="/api/report", tags=["report"])

CLOUDS: dict[Cloud, str] = {"aws": "AWS", "azure": "Azure", "gcp": "Google Cloud"}
MAX_TESTED = 200
MAX_PLACES = 20
SHOWN_FAILURES = 10
SHOWN_REASONS = 12
SHOWN_ITEMS = 20
SHOWN_LINKS = 200
INTERNET = {"*", "internet", "any"}
# These hold or allow other parts. They do not stop by themselves, so they are not tested.
_HOLDERS = {"virtual_network", "subnet", "network_firewall", "workload_identity"}
_HOLDER_TYPES = {"azurerm_resource_group", "aws_db_subnet_group", "aws_db_parameter_group"}


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: Graph
    target_cloud: Cloud | None = Field(
        default=None, description="Also say what changes when the design moves to this cloud."
    )
    title: str = Field(default="", max_length=100, description="The name of the system.")
    warnings: list[Annotated[str, Field(max_length=1000)]] = Field(
        default_factory=list,
        max_length=200,
        description="What could not be read, as returned when the design was read.",
    )
    warning_count: int | None = Field(
        default=None, ge=0, description="How many warnings there were, when not all are given."
    )
    notes: DesignNotes | None = Field(
        default=None,
        description="What Archmorph said about a design that it proposed, as returned with it.",
    )


class ReportResult(BaseModel):
    name: str = "decision-report.html"
    html: str


def _count(number: int, one: str, many: str) -> str:
    return f"{number:,} {one if number == 1 else many}"


def _product(node: Node) -> str:
    """Name the product, or else the type as the file writes it."""
    known = None if node.kind == "unknown" else node.kind
    return product_name(node) or known or "Unknown type"


def _readable(name: str) -> str:
    name = name.replace("_", " ")
    return name[:1].upper() + name[1:]


def _and(items: list[str]) -> str:
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)


def _text(value: str) -> str:
    return html.escape(visible(value))


def _is_internet(address: str) -> bool:
    """True for every way to write all addresses, such as ``0.0.0.0/0`` or ``::/0``."""
    if address.lower() in INTERNET:
        return True
    try:
        return ip_network(address, strict=False).prefixlen == 0
    except ValueError:
        return False


def _is_link(source: str) -> bool:
    try:
        address = urlsplit(source)
    except ValueError:  # Evidence can be any text, also one that only starts like an address.
        return False
    return address.scheme == "https" and bool(address.hostname)


class _Sources:
    """Numbers each source once, in the order in which the report uses it."""

    def __init__(self) -> None:
        self.numbers: dict[str, int] = {}

    def cite(self, sources: Iterable[str]) -> str:
        numbers = {self.numbers.setdefault(s, len(self.numbers) + 1) for s in sources}
        return "".join(f' <a class="cite" href="#s{n}">[{n}]</a>' for n in sorted(numbers))

    def list(self) -> str:
        items = []
        for source, number in self.numbers.items():
            shown = _text(source)
            if _is_link(source):
                shown = f'<a href="{html.escape(source)}" rel="noreferrer">{shown}</a>'
            items.append(f'<li id="s{number}"><bdi>{shown}</bdi></li>')
        return f'<ol class="sources">{"".join(items)}</ol>'


class _Writer:
    def __init__(self, request: ReportRequest) -> None:
        self.request = request
        self.graph = request.graph
        self.nodes = {node.id: node for node in self.graph.nodes}
        self.sources = _Sources()
        self.links: dict[tuple[str, str], list[Connection]] = defaultdict(list)
        for link in self.graph.connections:
            self.links[(link.source, link.target)].append(link)
        self.labels = self._labels()

    def _labels(self) -> dict[str, str]:
        """Name each part as the app does, and add its product where two names are the same."""

        def add(labels: dict[str, str], more: Callable[[Node], str]) -> dict[str, str]:
            count = Counter(labels.values())
            return {
                key: f"{label} ({more(self.nodes[key])})" if count[label] > 1 else label
                for key, label in labels.items()
            }

        plain = {node.id: _readable(node.name) for node in self.graph.nodes}
        return add(add(plain, _product), lambda n: n.id)

    def name(self, node_id: str) -> str:
        return f"<bdi>{_text(self.labels[node_id])}</bdi>"

    def names(self, node_ids: list[str]) -> str:
        shown = [self.name(node_id) for node_id in node_ids[:SHOWN_ITEMS]]
        if len(node_ids) > SHOWN_ITEMS:
            shown.append(f"{len(node_ids) - SHOWN_ITEMS:,} more")
        return _and(shown)

    # What stops?

    def tested(self) -> list[str]:
        """Return the parts to switch off, those with the most links first."""
        links = Counter(
            end for link in self.graph.connections for end in (link.source, link.target)
        )
        parts = []
        for node in self.graph.nodes:
            capability = lookup_terraform_type(node.kind)
            holder = capability is not None and capability.name in _HOLDERS
            if not holder and node.kind not in _HOLDER_TYPES:
                parts.append(node.id)
        return sorted(parts, key=lambda node_id: (-links[node_id], node_id))

    def reason(self, effect: Effect) -> str:
        """Say why a part is affected, with the line that links it to the part before it."""
        if len(effect.path) < 2:
            return ""
        before, node_id = effect.path[-2:]
        name = self.name(before)
        forward = [k for k in self.links[(before, node_id)] if k.kind == "sends_to"]
        backward = self.links[(node_id, before)]
        if effect.status == "unreachable" or not backward:
            words = (
                "requests come through" if effect.status == "unreachable" else "it lost a way in:"
            )
            return f"{words} {name}{self.proof(forward)}"
        verbs = {"needs": "needs", "sends_to": "sends requests to", "placed_in": "runs in"}
        used = [link for link in backward if link.kind in verbs]
        verb = verbs.get(used[0].kind, "is linked to") if used else "is linked to"
        return f"it {verb} {name}{self.proof(used[:1])}"

    def proof(self, links: list[Connection]) -> str:
        """Cite the links, and say so when one was worked out instead of read."""
        note = " (worked out, not read)" if any(_worked_out(k) for k in links) else ""
        return note + self.sources.cite(link.evidence.source for link in links)

    def link_list(self) -> str:
        """Write the links as text, also for those who cannot see the picture."""
        verbs = {
            "needs": "needs",
            "sends_to": "sends requests to",
            "placed_in": "runs in",
            "unknown": "is linked to",
        }
        links = self.graph.connections
        items = [
            f"<li>{self.name(k.source)} {verbs[k.kind]} {self.name(k.target)}{self.proof([k])}</li>"
            for k in links[:SHOWN_LINKS]
        ]
        if len(links) > SHOWN_LINKS:
            items.append(f"<li>And {_count(len(links) - SHOWN_LINKS, 'more', 'more')}.</li>")
        return f"<h3>How the parts are linked</h3><ul>{''.join(items)}</ul>" if items else ""

    def failure_details(self, node_id: str) -> str:
        result = analyze_failure(self.graph, Failure(type="node", value=node_id))
        words = {"failed": "stops", "unreachable": "cannot be reached", "degraded": "is weakened"}
        order = list(words)
        effects = sorted(
            (effect for effect in result.affected if effect.node_id != node_id),
            key=lambda effect: (order.index(effect.status), len(effect.path), effect.node_id),
        )
        items = [
            f"<li>{self.name(e.node_id)} {words[e.status]}: {self.reason(e)}.</li>"
            for e in effects[:SHOWN_REASONS]
        ]
        if len(effects) > SHOWN_REASONS:
            items.append(f"<li>And {len(effects) - SHOWN_REASONS:,} more.</li>")
        if result.unknown:
            items.append(f"<li>We cannot tell for {self.names(result.unknown)}.</li>")
        return f"<h3>Why, if {self.name(node_id)} stops</h3><ul>{''.join(items)}</ul>"

    # The sections

    def parts(self) -> str:
        rows = []
        # The marks column appears only when a part has a mark, so older reports stay the same.
        with_marks = any(node.marks for node in self.graph.nodes)
        for node in self.graph.nodes:
            place = ", ".join([*([node.region] if node.region else []), *node.zones])
            marks = "; ".join(
                f"{_MARKS[mark.name]} ({_READ[mark.evidence.status].lower()}"
                f"{self.sources.cite([mark.evidence.source])})"
                for mark in node.marks
            )
            known = f"{_READ[node.evidence.status]}{self.sources.cite([node.evidence.source])}"
            rows.append(
                f'<tr><th scope="row">{self.name(node.id)}</th>'
                f"<td>{_text(_product(node))}</td>"
                f"<td>{_text(place) if place else 'Not recorded'}</td>"
                + (f"<td>{marks or 'No mark'}</td>" if with_marks else "")
                + f"<td>{known}</td></tr>"
            )
        heads = ["Part", "Product", "Place", *(["Marks"] if with_marks else []), "How we know"]
        return _table("Every part", heads, rows)

    def open_parts(self) -> list[tuple[str, str, str]]:
        """Return each part that is open to the internet, with the words and the source."""
        found = []
        for node in self.graph.nodes:
            for setting in node.settings or []:
                value = setting.value
                if setting.name == "public_access" and value is True:
                    found.append((node.id, "public access is on", setting.source))
                elif isinstance(value, str) and setting.name == "inbound_rule":
                    if _is_internet(value):
                        ports = setting.ports or "ports that are not known"
                        where = "all ports" if ports == "all" else f"port {ports}"
                        found.append((node.id, where if setting.ports else ports, setting.source))
        return found

    def places(self) -> tuple[list[tuple[str, FailureResult]], list[str]]:
        """Test each zone and region that the design names, and say what was not tested."""
        found: dict[tuple[str, str], FailureResult] = {}
        named: set[tuple[str, str]] = set()
        for node in self.graph.nodes:
            zones = [("Zone", zone) for zone in node.zones]
            for kind, value in [*zones, *([("Region", node.region)] if node.region else [])]:
                # An Azure zone is a number in a region.
                region = node.region if kind == "Zone" and node.provider == "azure" else None
                place = (kind, f"{value} in {region}" if region else value)
                if place in named:
                    continue
                named.add(place)
                if len(found) == MAX_PLACES:
                    continue
                try:
                    failure = Failure.model_validate(
                        {"type": kind.lower(), "value": value, "region": region}
                    )
                    found[place] = analyze_failure(self.graph, failure, paths=False)
                except ValueError:
                    continue
        missing = []
        if len(named) > len(found):
            places = _count(len(named) - len(found), "more place was", "more places were")
            missing.append(f"{places} not tested.")
        return [(f"{kind} {value}", result) for (kind, value), result in found.items()], missing

    def unknowns(self) -> tuple[list[str], int]:
        """Return the points to show and how many there are, also those that are not shown."""
        nodes, cite = self.graph.nodes, self.sources.cite
        items = []
        if ids := [n.id for n in nodes if n.evidence.status == "proposed"]:
            parts = _count(len(ids), "part is a proposal", "parts are a proposal")
            items.append(f"{parts} and may not exist yet. A person should decide on each of them.")
        if ids := [n.id for n in nodes if not product_name(n) and not helper_note(n.kind)]:
            items.append(f"The app does not know the type of {self.names(ids)}.")
        if ids := [n.id for n in nodes if engine_is_missing(n)]:
            items.append(
                f"The design does not say which database {self.names(ids)} {_is(ids)}. "
                "This report assumes PostgreSQL."
            )
        if ids := [n.id for n in nodes if n.evidence.status == "inferred"]:
            items.append(f"{self.names(ids)} {_was(ids)} worked out, not read. Check the type.")
        worked_out = [
            k
            for k in self.graph.connections
            if k.kind == "needs" and k.kind_status == "inferred" and not _worked_out(k)
        ]
        if worked_out:
            number = _count(len(worked_out), "link", "links")
            items.append(
                f"For {number} we concluded that one part needs the other, because it refers to "
                "it. A person should confirm this."
            )
        if guessed := [k for k in self.graph.connections if _worked_out(k)]:
            were = _count(len(guessed), "link was", "links were")
            items.append(f"{were} worked out, not read. A person should confirm this.")
        if ids := [n.id for n in nodes if not n.region and not n.zones]:
            parts = _count(len(ids), "part has", "parts have")
            items.append(f"{parts} no recorded place, so the test of places is not complete.")
        if ids := [n.id for n in nodes if n.settings is None]:
            parts = _count(len(ids), "part", "parts")
            items.append(
                f"For {parts} we have no settings, such as encryption, backups or public access."
            )
        total = len(items)

        links = [k for k in self.graph.connections if k.kind == "unknown"]
        for link in links[:SHOWN_ITEMS]:
            items.append(
                f"The design does not say why {self.name(link.source)} is linked to "
                f"{self.name(link.target)}{cite([link.evidence.source])}."
            )
        unread = [(n, [s for s in n.settings or [] if s.value is None]) for n in nodes]
        unread = [(node, settings) for node, settings in unread if settings]
        for node, settings in unread[:SHOWN_ITEMS]:
            names = _and(sorted({_setting(s.name) for s in settings}))
            sources = cite(s.source for s in settings[:3])
            items.append(f"The {names} of {self.name(node.id)} could not be read{sources}.")
        warnings, warning_count = self.request.warnings, self.request.warning_count or 0
        items += [f"<bdi>{_text(warning)}</bdi>" for warning in warnings[:SHOWN_ITEMS]]
        for all_of, one, many in (
            (links, "link without a reason", "links without a reason"),
            (unread, "part with settings that could not be read", "parts with such settings"),
            (warnings, "warning from reading the files", "warnings from reading the files"),
        ):
            size = max(warning_count, len(warnings)) if all_of is warnings else len(all_of)
            shown = min(len(all_of), SHOWN_ITEMS)
            if size > shown:
                items.append(f"{'And ' if shown else ''}{_count(size - shown, one, many)}.")
            total += size
        return items, total


_READ = {
    "observed": "Read",
    "inferred": "Worked out",
    "stated": "Stated by a person",
    "proposed": "Proposed",
}
_MARKS = {
    "sensitive": "Sensitive",
    "open_to_outsiders": "Open to outsiders",
    "way_out": "Way out",
}
_SETTINGS = {
    "inbound_rule": "firewall rules",
    "public_access": "public access",
    "deletion_protection": "deletion protection",
    "backup_retention_days": "backup retention",
    "multi_zone": "use of several zones",
    "engine_version": "engine version",
    "copies": "number of copies",
}


def _worked_out(link: Connection) -> bool:
    return link.evidence.status == "inferred"


def _setting(name: str) -> str:
    return _SETTINGS.get(name, name)


def _is(ids: list[str]) -> str:
    return "is" if len(ids) == 1 else "are"


def _was(ids: list[str]) -> str:
    return "was" if len(ids) == 1 else "were"


def _table(caption: str, heads: list[str], rows: list[str]) -> str:
    head = "".join(f'<th scope="col">{item}</th>' for item in heads)
    return (
        f'<div class="wide"><table><caption>{caption}</caption>'
        f"<thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def _numbers(result: FailureResult, itself: str = "") -> tuple[int, int, int, int]:
    count = Counter(e.status for e in result.affected if e.node_id != itself)
    unknown = set(result.unknown) - {e.node_id for e in result.affected}
    return count["failed"], count["unreachable"], count["degraded"], len(unknown)


def _cells(numbers: tuple[int, ...]) -> str:
    return "".join(f"<td>{number:,}</td>" for number in numbers)


_EFFECTS = ["Stop", "Cannot be reached", "Weakened", "We cannot tell"]


def _what_stops(writer: _Writer) -> tuple[str, str, str | None]:
    """Return the section, one sentence for the conclusion, and the part that matters most."""
    candidates = writer.tested()
    results = {
        node_id: analyze_failure(writer.graph, Failure(type="node", value=node_id), paths=False)
        for node_id in candidates[:MAX_TESTED]
    }
    numbers = {node_id: _numbers(result, node_id) for node_id, result in results.items()}

    def weight(node_id: str) -> tuple[int, int, str]:
        failed, unreachable, degraded, _ = numbers[node_id]
        return (-(failed + unreachable), -degraded, node_id)

    ranked = sorted((n for n in results if any(numbers[n])), key=weight)
    body = "<p>We switched off one part at a time and followed the links.</p>"
    others = len(writer.graph.nodes) - 1
    worst = ranked[0] if ranked and any(numbers[ranked[0]][:3]) else None
    if worst is None:
        sentence = "No single part takes another one down, as far as the design says."
        if len(candidates) < len(writer.graph.nodes):
            sentence = f"Apart from networks, permissions and groups, n{sentence[1:]}"
    else:
        failed, unreachable, degraded, _ = numbers[worst]
        effects = [
            f"{number:,} {word}"
            for number, word in (
                (failed, "stop with it" if failed != 1 else "stops with it"),
                (unreachable, "cannot be reached"),
                (degraded, "are weakened" if degraded != 1 else "is weakened"),
            )
            if number
        ]
        sentence = (
            f"If <strong>{writer.name(worst)}</strong> stops, {_and(effects)}. "
            f"The system has {_count(others, 'other part', 'other parts')}."
        )
    if ranked:
        rows = [
            f'<tr><th scope="row">{writer.name(n)}</th>{_cells(numbers[n])}</tr>'
            for n in ranked[:SHOWN_FAILURES]
        ]
        body += _table("The parts that matter most", ["If this stops", *_EFFECTS], rows)
        body += "".join(writer.failure_details(node_id) for node_id in ranked[:3])
    else:
        body += f"<p>{sentence}</p>"
    if len(candidates) > MAX_TESTED:
        body += (
            f"<p>We tested the {MAX_TESTED:,} parts with the most links, "
            f"out of {len(candidates):,}.</p>"
        )
    places, missing = writer.places()
    if places:
        rows = [
            f'<tr><th scope="row"><bdi>{_text(place)}</bdi></th>{_cells(_numbers(result))}</tr>'
            for place, result in places
        ]
        body += _table("If a whole place fails", ["Place", *_EFFECTS], rows)
    body += "".join(f"<p>{sentence}</p>" for sentence in missing)
    body += (
        '<p class="small">Networks, permissions and groups are left out, because they do not '
        "stop by themselves. The list of links shows what depends on them.</p>"
    )
    return body, sentence, worst


def _what_is_open(writer: _Writer) -> tuple[str, str]:
    found = writer.open_parts()
    if not found:
        read = any(node.settings is not None for node in writer.graph.nodes)
        if read:
            text = (
                "We found nothing that is open to the internet in the settings that we could read."
            )
        else:
            text = "The design has no settings, so we cannot say what is open to the internet."
        return f"<p>{text}</p>", ""
    ids = list(dict.fromkeys(node_id for node_id, _, _ in found))
    where = f" ({_text(found[0][1])})" if len(found) == 1 else ""
    items = [
        f"<li>{writer.name(node_id)}: {_text(words)}{writer.sources.cite([source])}</li>"
        for node_id, words, source in found[:SHOWN_LINKS]
    ]
    if len(found) > SHOWN_LINKS:
        items.append(f"<li>And {_count(len(found) - SHOWN_LINKS, 'more', 'more')}.</li>")
    opened = _count(len(ids), "part is", "parts are")
    sentence = f"<strong>{opened} open to the internet</strong>: {writer.names(ids)}{where}."
    return f"<ul>{''.join(items)}</ul>", sentence


def _what_changes(writer: _Writer, target: Cloud) -> tuple[str, str]:
    cloud = CLOUDS[target]
    result = morph_cloud(writer.graph, target)
    moved = {node.id: node for node in result.graph.nodes}
    groups: dict[str, list[MorphEntry]] = defaultdict(list)
    for entry in result.report.entries:
        groups["helper" if entry.goes_with else entry.verdict].append(entry)
    lost, there = groups["unsupported"], groups["unchanged"]
    changed = groups["works_with_changes"] + groups["equivalent"]
    clauses = [f"{_count(len(changed), 'part has', 'parts have')} a matching product"]
    if lost:
        clauses.append(f"<strong>{_count(len(lost), 'needs', 'need')} a decision</strong>")
    if helpers := groups["helper"]:
        clauses.append(f"{_count(len(helpers), 'goes', 'go')} with another part")
    if there:
        clauses.append(f"{_count(len(there), 'is', 'are')} already there")
    sentence = f"Moving to {cloud}: {_and(clauses)}."
    body = (
        "<p>Moving changes the products, not how the parts depend on each other. What stops today "
        "also stops there, until the design changes too.</p>"
    )
    if lost:
        items = "".join(
            f"<li>{writer.name(e.node_id)} "
            f"({_text(_product(writer.nodes[e.node_id]))}). "
            f"{_text(' '.join(e.differences))}</li>"
            for e in lost
        )
        body += f"<h3>No match in {cloud}: decide what to do</h3><ul>{items}</ul>"
    if changed:
        body += (
            "<h3>Works, with differences</h3><p>Choose a place for every part that moves. "
            "Its settings do not come along.</p>"
            f"{_changes(writer, changed, moved)}"
        )
    if helpers:
        notes: dict[str, list[str]] = defaultdict(list)
        for entry in helpers:
            notes[entry.goes_with or ""].append(entry.node_id)
        items = "".join(f"<li>{writer.names(n)}: {_text(note)}</li>" for note, n in notes.items())
        body += f"<h3>No decision of their own</h3><ul>{items}</ul>"
    return body, sentence


def _changes(writer: _Writer, entries: list[MorphEntry], moved: dict[str, Node]) -> str:
    """Write each kind of move once, with all the parts that it applies to."""
    groups: dict[tuple[str, str, tuple[str, ...]], list[MorphEntry]] = defaultdict(list)
    for entry in entries:
        before = _product(writer.nodes[entry.node_id])
        after = _product(moved[entry.node_id])
        groups[(before, after, tuple(entry.differences))].append(entry)
    body = ""
    for (before, after, differences), group in groups.items():
        items = "".join(f"<li>{_text(difference)}</li>" for difference in differences)
        to_set: dict[str, list[str]] = defaultdict(list)
        for entry in group:
            for setting in entry.settings_to_set:
                to_set[_setting(setting)].append(entry.node_id)
        if to_set:
            settings = "; ".join(f"{name} of {writer.names(n)}" for name, n in to_set.items())
            items += f"<li><strong>Set again:</strong> {settings}.</li>"
        body += (
            f"<h4>{_text(before)} becomes {_text(after)}</h4>"
            f"<p>For {writer.names([entry.node_id for entry in group])}."
            f"{writer.sources.cite(group[0].sources)}</p><ul>{items}</ul>"
        )
    return body


def _proposed(writer: _Writer) -> str:
    """List the parts in their areas, with the product and the reason of each."""
    areas: dict[str, list[Node]] = defaultdict(list)
    for node in writer.graph.nodes:
        areas[node.area or OTHER_AREA].append(node)
    body = ""
    for area, nodes in areas.items():
        items = []
        for node in nodes:
            if node.evidence.status == "proposed":
                why = _text(node.evidence.source)
            else:
                why = _READ[node.evidence.status] + writer.sources.cite([node.evidence.source])
            items.append(
                f'<li dir="auto"><strong>{_text(writer.labels[node.id])}</strong> '
                f"({_text(_product(node))}): {why}</li>"
            )
        body += f'<h3 dir="auto">{_text(area)}</h3><ul class="notes">{"".join(items)}</ul>'
    return body or "<p>The design has no parts.</p>"


def _assumed(notes: DesignNotes) -> str:
    if not notes.assumptions:
        return "<p>The proposal names nothing that was assumed.</p>"
    items = "".join(f'<li dir="auto">{_text(item)}</li>' for item in notes.assumptions)
    return (
        "<p>The person did not say these things, so the proposal decided them.</p>"
        f'<ul class="notes">{items}</ul>'
    )


def _to_decide(notes: DesignNotes) -> str:
    if not notes.questions:
        return "<p>The proposal names no open questions.</p>"
    body = "<p>Each answer could change the design.</p>"
    for question in notes.questions:
        options = "".join(f'<li dir="auto">{_text(option)}</li>' for option in question.options)
        body += (
            f'<h3 dir="auto">{_text(question.question)}</h3>'
            f'<p>The options:</p><ul class="notes">{options}</ul>'
            f"<p>What the design does now: <strong><bdi>{_text(question.chosen)}</bdi></strong></p>"
        )
    return body


def write_report(request: ReportRequest) -> str:
    writer = _Writer(request)
    notes = request.notes
    title = _text(request.title.strip() or (notes.title if notes else "") or "Your system")
    today = date.today()
    stops, stops_sentence, worst = _what_stops(writer)
    is_open, open_sentence = _what_is_open(writer)
    sections = []
    if notes:
        sections.append(("What is proposed?", _proposed(writer)))
        sections.append(("What was assumed?", _assumed(notes)))
        sections.append(("What is still to decide?", _to_decide(notes)))
    sections.append(("What stops, and what does it take with it?", stops))
    sections.append(("What is open to the internet?", is_open))
    conclusion = [stops_sentence, open_sentence]
    if request.target_cloud:
        changes, move_sentence = _what_changes(writer, request.target_cloud)
        sections.append((f"What changes in {CLOUDS[request.target_cloud]}?", changes))
        conclusion.append(move_sentence)
    unknowns, open_points = writer.unknowns()
    known = "<p>We found nothing that we could not read.</p>"
    sections.append(
        (
            "What do we not know?",
            (f"<ul>{''.join(f'<li>{item}</li>' for item in unknowns)}</ul>" if unknowns else known)
            + "<p>This report does not look at prices, permissions, speed, the amount of data or "
            "the software inside the parts. It is calculated from the design. Nobody tested the "
            "real system.</p>",
        )
    )
    if unknowns:
        conclusion.append(
            f"{_count(open_points, 'open point', 'open points')} could change this answer."
        )
    if notes and notes.questions:
        questions = _count(len(notes.questions), "question is", "questions are")
        conclusion.append(f"<strong>{questions} still to decide</strong> for this proposal.")
    sections.append(("What is in the system?", writer.parts() + writer.link_list()))
    names = {node.id: _readable(node.name) for node in request.graph.nodes}
    drawing = picture(writer.graph, names, _product, worst)
    body = "".join(f"<section><h2>{head}</h2>{text}</section>" for head, text in sections)
    points = "".join(f"<li>{sentence}</li>" for sentence in conclusion if sentence)
    about = ""
    if notes:
        about = (
            f'<p class="summary" dir="auto">{_text(notes.summary)}</p>'
            '<p class="notice"><strong>This is a proposal.</strong> Archmorph made it with an AI '
            "model from what a person asked for. People must check it before anyone builds it.</p>"
        )
    checked = catalog.last_verified
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Decision report: {title}</title><style>{_STYLE}</style></head><body><main>"
        f'<p class="small">Decision report, {today.day} {today:%B %Y}</p>'
        f'<h1 dir="auto">{title}</h1>{about}'
        f'<section class="conclusion"><h2>Conclusion</h2><ul>{points}</ul></section>'
        f"{drawing}{body}<section><h2>Sources</h2>"
        "<p>A name with a number, such as main.tf:12, is a file and a line. Vendor pages were last "
        f"checked on {checked.day} {checked:%B %Y}.</p>{writer.sources.list()}</section>"
        '<footer class="small">Made with Archmorph.</footer></main></body></html>\n'
    )


_STYLE = """
:root{color-scheme:light dark;--ink:#1d2433;--muted:#5a6275;--paper:#fff;--line:#d9dce3;
--soft:#f4f6fa;--accent:#2457d6;--bad:#b3261e;--bad-soft:#fdeceb}
@media (prefers-color-scheme:dark){:root{--ink:#e9ebf1;--muted:#a9b0c0;--paper:#171a21;
--line:#3a4050;--soft:#20242e;--accent:#8fb0ff;--bad:#ff9d94;--bad-soft:#3b2222}}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:40px 20px}
h1{font-size:2rem;line-height:1.2;margin:4px 0 24px}
h2{font-size:1.35rem;line-height:1.3;margin:40px 0 12px}
h3{font-size:1.05rem;margin:24px 0 8px}
h4{font-size:1rem;margin:20px 0 4px}
p,ul{margin:0 0 12px}ul{padding-left:22px}li{margin:4px 0}
a{color:var(--accent)}h1,h3,.summary,bdi,li{overflow-wrap:anywhere}
.small{color:var(--muted);font-size:.9rem}
.cite{font-size:.8rem;text-decoration:none;white-space:nowrap}
.cite:hover,.cite:focus{text-decoration:underline}
.conclusion{background:var(--soft);border-radius:12px;padding:20px 24px;font-size:1.1rem}
.conclusion h2{margin:0 0 8px}
.summary{font-size:1.15rem}.notes{padding-inline:22px}
.notice{border-left:4px solid var(--accent);background:var(--soft);padding:12px 16px}
.wide{overflow-x:auto;margin:16px 0}
table{border-collapse:collapse;width:100%;font-size:.95rem}
caption{text-align:left;font-weight:600;padding-bottom:6px}
th,td{text-align:left;vertical-align:top;padding:8px 12px 8px 0;border-bottom:1px solid var(--line)}
.sources{font-size:.9rem;padding-left:36px}
.picture{margin:24px 0;overflow-x:auto}
.picture svg{display:block;max-width:100%;min-width:560px;height:auto}
.picture rect{fill:var(--soft);stroke:var(--line)}
.picture .worst rect{fill:var(--bad-soft);stroke:var(--bad);stroke-width:2}
.picture text{fill:var(--ink);font:600 13px system-ui,sans-serif}
.picture .product{fill:var(--muted);font-weight:400;font-size:11px}
.picture .worst .flag{fill:var(--bad);font-size:11px}
.picture path{fill:none;stroke:var(--muted);stroke-width:1.5}
.picture .tip{fill:var(--muted);stroke:none}
.picture .area rect{fill:none;stroke:var(--line);stroke-width:1.5}
.picture .area text{fill:var(--muted);font-size:12px;letter-spacing:.02em}
:target{background:var(--soft);outline:2px solid var(--accent)}
@media print{main{max-width:none;padding:0}h2,h3,h4,caption{break-after:avoid}
tr,li,.conclusion,.notice,.picture{break-inside:avoid}.wide{overflow:visible}}
""".replace("\n", "")


@router.post("")
def report(request: ReportRequest) -> ReportResult:
    """Write the decision report as one HTML file."""
    return ReportResult(html=write_report(request))
