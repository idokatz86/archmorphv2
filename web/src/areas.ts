import dagre from "dagre";
import type { GraphConnection, GraphNode } from "./graph";

export type AreaBox = { name: string; x: number; y: number; width: number; height: number };
export type AreaLayout = { positions: Map<string, { x: number; y: number }>; boxes: AreaBox[] };

export const otherArea = "Other parts";
const padding = 20;
const heading = 44;
const gapX = 28;
const gapY = 24;
const areaGapX = 84;
const areaGapY = 32;

/** True when a design says in which area its parts belong, so that it is drawn in areas. */
export function hasAreas(nodes: GraphNode[]): boolean {
  const named = nodes.filter((node) => node.area);
  return new Set(named.map((node) => node.area)).size > 1 && named.length * 2 > nodes.length;
}

/** The place of each part in the flow of requests, from the left. Placement says nothing here. */
function flowOrder(nodes: GraphNode[], connections: GraphConnection[]): Map<string, number> {
  const graph = new dagre.graphlib.Graph();
  graph.setGraph({ rankdir: "LR" });
  graph.setDefaultEdgeLabel(() => ({}));
  const ids = new Map(nodes.map((node, index) => [node.id, String(index)]));
  for (const id of ids.values()) graph.setNode(id, { width: 10, height: 10 });
  for (const { source, target, kind } of connections) {
    const ends = [ids.get(source), ids.get(target)];
    if (kind !== "placed_in" && ends[0] && ends[1]) graph.setEdge(ends[0], ends[1]);
  }
  dagre.layout(graph);
  return new Map([...ids].map(([id, key]) => [id, graph.node(key).x]));
}

/**
 * Places the parts of each area together, and the areas in columns: first down, then to the
 * right, in the order in which requests reach them. The number of columns follows the window.
 */
export function layoutAreas(
  nodes: GraphNode[],
  connections: GraphConnection[],
  card: { width: number; height: number },
  aspect: number,
  oneColumn: boolean,
): AreaLayout {
  const flow = flowOrder(nodes, connections);
  const members = new Map<string, GraphNode[]>();
  for (const node of nodes) {
    const name = node.area || otherArea;
    members.set(name, [...(members.get(name) ?? []), node]);
  }
  const areas = [...members].map(([name, parts], index) => {
    parts.sort((a, b) => (flow.get(a.id) ?? 0) - (flow.get(b.id) ?? 0));
    const across = parts.length === 1 && !oneColumn ? 1 : 2;
    const down = Math.ceil(parts.length / across);
    const reach = parts.reduce((sum, part) => sum + (flow.get(part.id) ?? 0), 0) / parts.length;
    return {
      name,
      parts,
      across,
      width: across * card.width + (across - 1) * gapX + 2 * padding,
      height: heading + down * card.height + (down - 1) * gapY + padding,
      // Parts without an area come last.
      order: name === otherArea ? Infinity : reach,
      index,
    };
  });
  areas.sort((a, b) => a.order - b.order || a.index - b.index);

  /** Fills the columns one after the other, each up to about the same height. */
  const fill = (count: number) => {
    const total = areas.reduce((sum, area) => sum + area.height + areaGapY, 0);
    const columns: (typeof areas)[] = [[]];
    let height = 0;
    for (const area of areas) {
      const last = columns.length === count;
      if (!last && height > 0 && height + area.height / 2 > total / count) {
        columns.push([]);
        height = 0;
      }
      columns.at(-1)?.push(area);
      height += area.height + areaGapY;
    }
    const widths = columns.map((column) => Math.max(...column.map((area) => area.width)));
    const heights = columns.map((column) =>
      column.reduce((sum, area) => sum + area.height + areaGapY, -areaGapY),
    );
    const width = widths.reduce((sum, item) => sum + item + areaGapX, -areaGapX);
    return { columns, widths, width, height: Math.max(...heights) };
  };
  const options = oneColumn
    ? [fill(1)]
    : Array.from({ length: Math.min(4, areas.length) }, (_, index) => fill(index + 1));
  // The smallest scale at which everything fits the window decides.
  const size = (option: { width: number; height: number }) =>
    Math.max(option.width / aspect, option.height);
  const best = options.reduce((a, b) => (size(b) < size(a) ? b : a));

  const positions: AreaLayout["positions"] = new Map();
  const boxes: AreaBox[] = [];
  let x = 0;
  best.columns.forEach((column, index) => {
    const width = best.widths[index] ?? 0;
    let y = 0;
    for (const area of column) {
      boxes.push({ name: area.name, x, y, width, height: area.height });
      area.parts.forEach((part, place) => {
        positions.set(part.id, {
          x: x + padding + (place % area.across) * (card.width + gapX),
          y: y + heading + Math.floor(place / area.across) * (card.height + gapY),
        });
      });
      y += area.height + areaGapY;
    }
    x += width + areaGapX;
  });
  return { positions, boxes };
}
