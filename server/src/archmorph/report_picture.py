"""Draw a small design as a picture inside the decision report, without scripts or files."""

import html
from collections import defaultdict
from collections.abc import Callable

from archmorph.graph import Graph, Node
from archmorph.ship import visible

MAX_PARTS = 24
PER_ROW = 4
WIDTH, HEIGHT = 190, 54
GAP_X, GAP_Y = 22, 44
FLAG = 18
AREA_HEAD, AREA_GAP = 26, 16
LANE, LANES = 6, 6
OTHER_AREA = "Other parts"


def _layers(ids: list[str], links: list[tuple[str, str]]) -> dict[str, int]:
    """Put each part below what points at it. A link that closes a circle is ignored."""
    targets: dict[str, list[str]] = defaultdict(list)
    for source, target in links:
        targets[source].append(target)
    order: list[str] = []
    state: dict[str, int] = {}
    circles: set[tuple[str, str]] = set()

    def visit(node_id: str) -> None:
        state[node_id] = 1
        for target in targets[node_id]:
            if target not in state:
                visit(target)
            elif state[target] == 1:
                circles.add((node_id, target))
        state[node_id] = 2
        order.append(node_id)

    pointed_at = {target for _, target in links}
    for node_id in sorted(ids, key=lambda item: (item in pointed_at, item)):
        if node_id not in state:
            visit(node_id)
    layers = dict.fromkeys(ids, 0)
    for node_id in reversed(order):
        for target in targets[node_id]:
            if (node_id, target) not in circles:
                layers[target] = max(layers[target], layers[node_id] + 1)
    return layers


def _areas(nodes: dict[str, Node], layers: dict[str, int]) -> list[tuple[str, list[str]]]:
    """Group the parts by area, or return nothing when no part names one.

    Every area that a part names is drawn, so the report keeps names that the app may leave out.
    The areas come in the order in which requests reach them, and so do the parts in each area.
    """
    if not any(node.area for node in nodes.values()):
        return []
    groups: dict[str, list[str]] = defaultdict(list)
    for node_id in sorted(nodes, key=lambda n: (layers[n], n)):
        groups[nodes[node_id].area or OTHER_AREA].append(node_id)
    return sorted(
        groups.items(),
        key=lambda item: (sum(layers[n] for n in item[1]) / len(item[1]), item[0]),
    )


def _short(text: str, length: int) -> str:
    text = visible(text)
    return html.escape(text if len(text) <= length else text[: length - 1].rstrip() + "\u2026")


def picture(
    graph: Graph,
    labels: dict[str, str],
    product: Callable[[Node], str],
    worst: str | None,
) -> str:
    """Return the picture, or nothing for a design that is too large to read as one."""
    links = sorted(
        {(k.source, k.target) for k in graph.connections if k.kind != "placed_in"}
        - {(k.source, k.source) for k in graph.connections}
    )
    linked = {end for link in links for end in link}
    nodes = {node.id: node for node in graph.nodes if node.id in linked}
    if not 2 <= len(nodes) <= MAX_PARTS:
        return ""
    layers = _layers(sorted(nodes), links)
    groups = _areas(nodes, layers)
    left = 14 if groups else 4
    rows: list[list[str]] = []
    tops: list[int] = []
    frames: list[tuple[str, int, int]] = []
    place: dict[str, tuple[int, float]] = {}

    def add(row: list[str], top: int) -> None:
        for index, node_id in enumerate(row):
            place[node_id] = (len(rows), index + (PER_ROW - len(row)) / 2)
        rows.append(row)
        tops.append(top)

    if groups:
        top = 0
        for area, members in groups:
            first = top + AREA_HEAD + FLAG
            for start in range(0, len(members), PER_ROW):
                add(members[start : start + PER_ROW], first + start // PER_ROW * (HEIGHT + GAP_Y))
            bottom = tops[-1] + HEIGHT + 12
            frames.append((area, top, bottom))
            top = bottom + AREA_GAP
    else:
        for layer in range(max(layers.values()) + 1):
            members = [node_id for node_id in sorted(nodes) if layers[node_id] == layer]
            # Below the parts that point at it, so that fewer lines cross.
            above = {n: [place[s][1] for s, t in links if t == n and s in place] for n in members}
            members.sort(key=lambda n: (sum(above[n]) / len(above[n]) if above[n] else 0, n))
            for start in range(0, len(members), PER_ROW):
                add(members[start : start + PER_ROW], FLAG + len(rows) * (HEIGHT + GAP_Y))

    def corner(node_id: str) -> tuple[int, int]:
        row, column = place[node_id]
        return left + round(column * (WIDTH + GAP_X)), tops[row]

    lines = []
    right = left + PER_ROW * (WIDTH + GAP_X) - GAP_X
    lanes, lowest = 0, 0
    for source, target in links:
        (x1, y1), (x2, y2) = corner(source), corner(target)
        x1, x2, half = x1 + WIDTH // 2, x2 + WIDTH // 2, GAP_Y // 2
        if place[target][0] == place[source][0] + 1:
            y1, end = y1 + HEIGHT, y2 - 8
            lines.append(f'<path d="M{x1} {y1}C{x1} {y1 + half} {x2} {end - half} {x2} {end}"/>')
        else:
            # Any other link runs in the gaps between rows and down the right side, so that it
            # never crosses a part.
            under, over = y1 + HEIGHT + 20, y2 - 16
            side = right + 14 + LANE * (lanes % LANES)
            lanes, lowest = lanes + 1, max(lowest, under)
            lines.append(f'<path d="M{x1} {y1 + HEIGHT}V{under}H{side}V{over}H{x2}V{y2 - 8}"/>')
        lines.append(f'<path class="tip" d="M{x2} {y2 - 1}l-5 -9h10z"/>')
    boxes = []
    for node_id, node in nodes.items():
        x, y = corner(node_id)
        flag = f'<text class="flag" x="{x}" y="{y - 5}">Matters most</text>'
        boxes.append(
            f"<g{' class="worst"' if node_id == worst else ''}>"
            f"<title>{html.escape(visible(labels[node_id]))}</title>"
            f'<rect x="{x}" y="{y}" width="{WIDTH}" height="{HEIGHT}" rx="10"/>'
            f'<text x="{x + 12}" y="{y + 23}">{_short(labels[node_id], 22)}</text>'
            f'<text class="product" x="{x + 12}" y="{y + 41}">'
            f"{_short(product(node), 29)}</text>"
            f"{flag if node_id == worst else ''}</g>"
        )
    others = len(graph.nodes) - len(nodes)
    note = ""
    if others:
        parts = "1 other part is" if others == 1 else f"{others:,} other parts are"
        note = f'<p class="small">{parts} not in the picture. The table has every part.</p>'
    width = 2 * left + PER_ROW * (WIDTH + GAP_X) + LANE * min(lanes, LANES)
    height = max(frames[-1][2] + 2 if frames else tops[-1] + HEIGHT + 4, lowest + 4)
    areas = "".join(
        f'<g class="area"><rect x="1" y="{top + 1}" width="{width - 2}" height="{bottom - top}" '
        f'rx="12"/><text x="{left}" y="{top + 20}">{_short(area, 60)}</text></g>'
        for area, top, bottom in frames
    )
    return (
        f'<div class="picture"><svg xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="The linked parts of the system{" in their areas" if frames else ""}. '
        f'The end of this report lists the links." '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f"{areas}{''.join(lines)}{''.join(boxes)}</svg>{note}</div>"
    )
