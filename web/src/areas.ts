import dagre from "dagre";
import type { GraphConnection, GraphNode } from "./graph";
import { type Point, simplify } from "./wrap";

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
  /** Room under each card, such as for marks that take a second line below it. */
  below = 0,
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
      height: heading + down * card.height + (down - 1) * (gapY + below) + padding + below,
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
          y: y + heading + Math.floor(place / area.across) * (card.height + gapY + below),
        });
      });
      y += area.height + areaGapY;
    }
    x += width + areaGapX;
  });
  return { positions, boxes };
}

type Rect = { x: number; y: number; width: number; height: number };

// Lines in a gap run at least this far apart, and keep `clearance` from cards and names.
const laneGap = 6.5;
const clearance = 3;
const portInset = 4;
const turnCost = 24;
const outside = 48;
// The overflow ring holds at most this many lanes on each side, and no grid has more points.
const ringLanes = 64;
const maxPoints = 400_000;

/**
 * The arrow at the end of a line, in pixels: its marker size, length and half height. An arrow
 * is drawn with `markerUnits: "userSpaceOnUse"`, so its size does not change with the line.
 */
export const arrowSize = 16;
export const arrowLength = (arrowSize * 5.5) / 20;
export const arrowHalf = (arrowSize * 4.5) / 20;
// Lines run straight this far from the side of a card, so an arrow ends before a turn.
const reach = arrowLength + 2;
// Around an arrow, no other line starts or ends this close on the same side of a card.
const arrowRoom = 2 * arrowHalf + 2;

/** The top of an area where its name is written. Lines keep out of it. */
export function nameBox(box: AreaBox): Rect {
  return { x: box.x + 16, y: box.y + 8, width: Math.max(0, box.width - 32), height: 34 };
}

/** Points between the edges, `laneGap` apart, so that each gap holds several lanes. */
function lanes(edges: number[], skip: (from: number, to: number) => boolean): number[] {
  const sorted = [...new Set(edges)].sort((a, b) => a - b);
  const points: number[] = [];
  for (let index = 1; index < sorted.length; index += 1) {
    const from = sorted[index - 1] as number;
    const to = sorted[index] as number;
    if (to - from <= 2 * clearance || skip(from, to)) continue;
    const count = Math.min(
      to - from > 2 * outside ? Infinity : 12,
      Math.max(1, Math.floor((to - from) / laneGap) - 1),
    );
    for (let lane = 1; lane <= count; lane += 1)
      points.push(from + ((to - from) * lane) / (count + 1));
  }
  return points;
}

/**
 * Routes for the lines of a design in areas. Each line leaves the side of its first card and
 * arrives at the side of its second, and runs only through free gaps: never behind a card or
 * through the name of an area. Lines take separate lanes, `laneGap` apart, and only cross.
 */
export function routeAreas(
  positions: Map<string, Point>,
  boxes: AreaBox[],
  connections: { id: string; source: string; target: string }[],
  card: { width: number; height: number },
): Map<string, Point[]> {
  // Room around the picture is used only when the gaps are full: then there is a lane there for
  // each line, up to `ringLanes`. A line that still finds no free lane gets no route, and is
  // drawn as an ordinary line rather than on top of another.
  return (
    routeWithin(positions, boxes, connections, card, outside, false) ??
    (routeWithin(
      positions,
      boxes,
      connections,
      card,
      outside + laneGap * Math.min(connections.length, ringLanes),
      true,
    ) as Map<string, Point[]>)
  );
}

function routeWithin(
  positions: Map<string, Point>,
  boxes: AreaBox[],
  connections: { id: string; source: string; target: string }[],
  card: { width: number; height: number },
  around: number,
  last: boolean,
): Map<string, Point[]> | null {
  const routes = new Map<string, Point[]>();
  const ids = [...positions.keys()];
  const cards = ids.map((id) => ({ ...(positions.get(id) as Point), ...card }));
  const index = new Map(ids.map((id, place) => [id, place]));
  if (!cards.length) return routes;
  const obstacles = [...cards, ...boxes.map(nameBox)];
  const all = [...cards, ...boxes];
  const left = Math.min(...all.map((rect) => rect.x)) - around;
  const right = Math.max(...all.map((rect) => rect.x + rect.width)) + around;
  const top = Math.min(...all.map((rect) => rect.y)) - around;
  const bottom = Math.max(...all.map((rect) => rect.y + rect.height)) + around;

  const cardXs = cards.flatMap((rect) => [rect.x, rect.x + rect.width]);
  const xs = [
    ...new Set([
      ...cardXs,
      ...lanes(
        [left, right, ...[...cards, ...boxes].flatMap((rect) => [rect.x, rect.x + rect.width])],
        // No lane runs down inside the width of a card.
        (from, to) => cards.some((rect) => from >= rect.x && to <= rect.x + rect.width),
      ),
    ]),
  ].sort((a, b) => a - b);
  const ys = lanes(
    [top, bottom, ...[...obstacles, ...boxes].flatMap((rect) => [rect.y, rect.y + rect.height])],
    () => false,
  );
  const width = xs.length;
  const size = width * ys.length;
  // A picture too large to route in time and memory keeps ordinary lines.
  if (size > maxPoints) return last ? routes : null;
  const column = new Map(xs.map((x, place) => [x, place]));
  const range = (values: number[], from: number, to: number) => {
    let first = 0;
    while (first < values.length && (values[first] as number) <= from) first += 1;
    let last = first;
    while (last < values.length && (values[last] as number) < to) last += 1;
    return [first, last] as const;
  };

  const blocked = new Uint8Array(size);
  for (const rect of obstacles) {
    const [i0, i1] = range(xs, rect.x - clearance, rect.x + rect.width + clearance);
    const [j0, j1] = range(ys, rect.y - clearance, rect.y + rect.height + clearance);
    for (let j = j0; j < j1; j += 1) for (let i = i0; i < i1; i += 1) blocked[j * width + i] = 1;
  }
  // Beside the left and right sides of a card, lines run only across, into or out of the card.
  const near = new Uint8Array(size);
  for (const rect of cards) {
    const [j0, j1] = range(ys, rect.y - clearance, rect.y + rect.height + clearance);
    for (const [from, to] of [
      [rect.x - reach, rect.x],
      [rect.x + rect.width, rect.x + rect.width + reach],
    ] as const) {
      const [i0, i1] = range(xs, from - 0.5, to + 0.5);
      for (let j = j0; j < j1; j += 1) for (let i = i0; i < i1; i += 1) near[j * width + i] = 1;
    }
  }
  // A port is a point on the left or right side of a card where one line starts or ends.
  // `side` is -1 on the left and 1 on the right: the way out of the card.
  const owner = new Int32Array(size).fill(-1);
  const side = new Int8Array(size);
  cards.forEach((rect, place) => {
    const [j0, j1] = range(ys, rect.y + portInset, rect.y + rect.height - portInset);
    for (const [x, way] of [
      [rect.x, -1],
      [rect.x + rect.width, 1],
    ] as const) {
      const i = column.get(x) as number;
      for (let j = j0; j < j1; j += 1) {
        owner[j * width + i] = place;
        side[j * width + i] = way;
      }
    }
  });

  // A point used by a line in one direction cannot be used by another line in that direction.
  // A line turns only where no other line passes.
  const used = [new Uint8Array(size), new Uint8Array(size)] as const;
  const nodeX = new Float64Array(size);
  const nodeY = new Float64Array(size);
  for (let node = 0; node < size; node += 1) {
    nodeX[node] = xs[node % width] as number;
    nodeY[node] = ys[Math.floor(node / width)] as number;
  }
  const point = (node: number) => ({ x: nodeX[node] as number, y: nodeY[node] as number });
  const steps = [
    [-1, 0],
    [1, 0],
    [-width, 1],
    [width, 1],
  ] as const;

  const ports: number[][] = cards.map(() => []);
  owner.forEach((place, node) => {
    if (place >= 0) ports[place]?.push(node);
  });
  // The ports on the same side of a card that are too close to an arrow at a port.
  const crowding = (node: number) => {
    const found: number[] = [];
    for (const step of [-width, width])
      for (
        let other = node + step;
        other >= 0 &&
        other < size &&
        owner[other] === owner[node] &&
        Math.abs((nodeY[other] as number) - (nodeY[node] as number)) < arrowRoom;
        other += step
      )
        found.push(other);
    return found;
  };
  // A port next to an arrow takes no other line.
  const reserved = new Uint8Array(size);
  const cost = new Float64Array(2 * size);
  const previous = new Int32Array(2 * size);
  const seen = new Int32Array(2 * size);
  const closed = new Int32Array(2 * size);
  let stamp = 0;
  const search = (from: number, to: number): number[] | null => {
    const goal = cards[to] as Rect;
    const middle = (node: number, rect: Rect) =>
      Math.abs((nodeY[node] as number) - (rect.y + rect.height / 2)) / 2;
    // A little more than the shortest way left, so that the search goes straight there.
    const estimate = (node: number) => {
      const x = nodeX[node] as number;
      const y = nodeY[node] as number;
      return (
        1.5 *
        (Math.max(goal.x - x, 0, x - goal.x - goal.width) +
          Math.max(goal.y - y, 0, y - goal.y - goal.height))
      );
    };
    // A state is a point and the direction of the last step: 0 across, 1 down.
    stamp += 1;
    const costOf = (state: number) => (seen[state] === stamp ? (cost[state] as number) : Infinity);
    const heap: number[] = [];
    const rank: number[] = [];
    const push = (state: number, value: number) => {
      heap.push(state);
      rank.push(value);
      let at = heap.length - 1;
      while (at > 0) {
        const parent = (at - 1) >> 1;
        if ((rank[parent] as number) <= value) break;
        heap[at] = heap[parent] as number;
        rank[at] = rank[parent] as number;
        at = parent;
      }
      heap[at] = state;
      rank[at] = value;
    };
    const pop = () => {
      const state = heap[0] as number;
      const lastState = heap.pop() as number;
      const lastRank = rank.pop() as number;
      if (heap.length) {
        let at = 0;
        for (;;) {
          let child = 2 * at + 1;
          if (child >= heap.length) break;
          if (child + 1 < heap.length && (rank[child + 1] as number) < (rank[child] as number))
            child += 1;
          if ((rank[child] as number) >= lastRank) break;
          heap[at] = heap[child] as number;
          rank[at] = rank[child] as number;
          at = child;
        }
        heap[at] = lastState;
        rank[at] = lastRank;
      }
      return state;
    };
    for (const node of ports[from] ?? []) {
      if (used[0][node] || reserved[node]) continue;
      const value = middle(node, cards[from] as Rect);
      seen[2 * node] = stamp;
      cost[2 * node] = value;
      previous[2 * node] = -1;
      push(2 * node, value + estimate(node));
    }
    while (heap.length) {
      const state = pop();
      const node = state >> 1;
      const direction = state & 1;
      if (closed[state] === stamp) continue;
      closed[state] = stamp;
      const spent = cost[state] as number;
      if (owner[node] === to && direction === 0 && previous[state] !== -1) {
        const path = [node];
        for (let at = previous[state] as number; at !== -1; at = previous[at] as number)
          path.push(at >> 1);
        return path.reverse();
      }
      const start = owner[node] === from;
      const i = node % width;
      for (const [step, way] of steps) {
        if (start && (way !== 0 || step !== side[node])) continue;
        if (way === 0 && ((step === -1 && i === 0) || (step === 1 && i === width - 1))) continue;
        const next = node + step;
        if (next < 0 || next >= size) continue;
        const arrive = owner[next] === to && way === 0 && step === -(side[next] as number);
        if (!arrive && (blocked[next] || owner[next] !== -1)) continue;
        if (way === 1 && (near[node] || near[next])) continue;
        if (used[way][next]) continue;
        if (arrive && (reserved[next] || crowding(next).some((other) => used[0][other]))) continue;
        const turn = !start && direction !== way;
        if (turn && (used[0][node] || used[1][node])) continue;
        const value =
          spent +
          Math.abs((nodeX[next] as number) - (nodeX[node] as number)) +
          Math.abs((nodeY[next] as number) - (nodeY[node] as number)) +
          (turn ? turnCost : 0) +
          (arrive ? middle(next, goal) : 0);
        const nextState = 2 * next + way;
        if (value < costOf(nextState)) {
          seen[nextState] = stamp;
          cost[nextState] = value;
          previous[nextState] = state;
          push(nextState, value + estimate(next));
        }
      }
    }
    return null;
  };

  const center = (rect: Rect) => ({ x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 });
  const order = connections
    .map((connection) => ({
      connection,
      from: index.get(connection.source),
      to: index.get(connection.target),
    }))
    .filter(
      (item): item is typeof item & { from: number; to: number } =>
        item.from !== undefined && item.to !== undefined && item.from !== item.to,
    )
    .map((item) => {
      const a = center(cards[item.from] as Rect);
      const b = center(cards[item.to] as Rect);
      return { ...item, length: Math.abs(a.x - b.x) + Math.abs(a.y - b.y) };
    })
    .sort((a, b) => a.length - b.length);
  for (const { connection, from, to } of order) {
    const path = search(from, to);
    if (!path && !last) return null;
    if (!path) continue;
    for (const other of crowding(path.at(-1) as number)) reserved[other] = 1;
    path.forEach((node, place) => {
      const before = path[place - 1];
      const after = path[place + 1];
      const ways = [before, after]
        .filter((other): other is number => other !== undefined)
        .map((other) => (Math.abs(other - node) === 1 ? 0 : 1));
      for (const way of ways) used[way][node] = 1;
    });
    routes.set(connection.id, simplify(path.map(point)));
  }
  return routes;
}
