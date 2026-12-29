import { describe, expect, it } from "vitest";
import { type Point, roundedPath, simplify, wrapLayout, wrapLimit } from "./wrap";

const card = { width: 224, height: 80 };
const aspect = 1440 / 860;

type Connection = { id: string; source: string; target: string };

/** Centers as the usual layout gives them: one column per rank, parts one under another. */
function columns(...sizes: [string, number][]) {
  const centers = new Map<string, Point>();
  sizes.forEach(([prefix, size], rank) => {
    for (let index = 0; index < size; index += 1) {
      centers.set(`${prefix}${index}`, { x: rank * 300, y: index * 116 - (size * 116) / 2 });
    }
  });
  return centers;
}

function functionsAndQueues() {
  const centers = columns(["fn", 60], ["queue", 7]);
  const connections: Connection[] = [];
  for (let index = 0; index < 60; index += 1) {
    connections.push({ id: `c${index}`, source: `fn${index}`, target: `queue${index % 7}` });
  }
  return { centers, connections };
}

function bounds(positions: Map<string, Point>) {
  const all = [...positions.values()];
  const left = Math.min(...all.map((point) => point.x));
  const top = Math.min(...all.map((point) => point.y));
  const right = Math.max(...all.map((point) => point.x + card.width));
  const bottom = Math.max(...all.map((point) => point.y + card.height));
  return { width: right - left, height: bottom - top };
}

type Segment = { from: Point; to: Point };
function segments(points: Point[]): Segment[] {
  return points.slice(1).map((to, index) => ({ from: points[index] as Point, to }));
}

function crossesCard(segment: Segment, position: Point) {
  const left = Math.min(segment.from.x, segment.to.x);
  const right = Math.max(segment.from.x, segment.to.x);
  const top = Math.min(segment.from.y, segment.to.y);
  const bottom = Math.max(segment.from.y, segment.to.y);
  return (
    right > position.x &&
    left < position.x + card.width &&
    bottom > position.y &&
    top < position.y + card.height
  );
}

function overlap(a: Segment, b: Segment) {
  const horizontal = (segment: Segment) => segment.from.y === segment.to.y;
  if (horizontal(a) !== horizontal(b)) return false;
  const axis = horizontal(a) ? "x" : "y";
  const other = horizontal(a) ? "y" : "x";
  if (a.from[other] !== b.from[other]) return false;
  const start = Math.max(Math.min(a.from[axis], a.to[axis]), Math.min(b.from[axis], b.to[axis]));
  const end = Math.min(Math.max(a.from[axis], a.to[axis]), Math.max(b.from[axis], b.to[axis]));
  return end - start > 0.5;
}

/** Checks every rule a reader relies on to follow a line to the right part. */
function expectReadable(
  result: NonNullable<ReturnType<typeof wrapLayout>>,
  connections: Connection[],
) {
  const placed = [...result.positions];
  for (const [index, [id, a]] of placed.entries()) {
    for (const [otherId, b] of placed.slice(index + 1)) {
      const apart =
        a.x + card.width <= b.x ||
        b.x + card.width <= a.x ||
        a.y + card.height <= b.y ||
        b.y + card.height <= a.y;
      expect(apart, `${id} overlaps ${otherId}`).toBe(true);
    }
  }
  for (const connection of connections) {
    const points = result.routes.get(connection.id) ?? [];
    const source = result.positions.get(connection.source) as Point;
    const target = result.positions.get(connection.target) as Point;
    expect(points[0]).toEqual({ x: source.x + card.width, y: source.y + card.height / 2 });
    expect(points.at(-1)).toEqual({ x: target.x, y: target.y + card.height / 2 });
    // The arrow arrives from the left, so it clearly points into its part.
    const last = points.at(-2) as Point;
    expect(last.y).toBe(target.y + card.height / 2);
    expect(last.x).toBeLessThan(target.x);
    for (const segment of segments(points)) {
      expect(segment.from.x === segment.to.x || segment.from.y === segment.to.y).toBe(true);
      for (const [id, position] of result.positions) {
        expect(crossesCard(segment, position), `${connection.id} runs behind ${id}`).toBe(false);
      }
    }
  }
  // Two lines share a stretch only when they come from the same part or go to the same part,
  // so a shared stretch never suggests a connection that does not exist.
  for (const [index, a] of connections.entries()) {
    for (const b of connections.slice(index + 1)) {
      if (a.source === b.source || a.target === b.target) continue;
      for (const first of segments(result.routes.get(a.id) ?? [])) {
        for (const second of segments(result.routes.get(b.id) ?? [])) {
          expect(overlap(first, second), `${a.id} runs along ${b.id}`).toBe(false);
        }
      }
    }
  }
}

describe("wrapLayout", () => {
  it(`keeps the usual layout when no column has more than ${wrapLimit} parts`, () => {
    const centers = columns(["fn", wrapLimit], ["queue", 3]);
    const connections = [...Array(wrapLimit).keys()].map((index) => ({
      id: `c${index}`,
      source: `fn${index}`,
      target: `queue${index % 3}`,
    }));
    expect(wrapLayout(centers, connections, aspect, card)).toBeNull();
  });

  it("spreads 60 functions over several columns so the picture has the window's shape", () => {
    const { centers, connections } = functionsAndQueues();
    const result = wrapLayout(centers, connections, aspect, card);
    expect(result).not.toBeNull();
    if (!result) return;
    expect(result.positions.size).toBe(67);
    const functionColumns = new Set(
      [...result.positions].filter(([id]) => id.startsWith("fn")).map(([, point]) => point.x),
    );
    expect(functionColumns.size).toBeGreaterThanOrEqual(4);
    const { width, height } = bounds(result.positions);
    expect(width / height / aspect).toBeGreaterThan(0.6);
    expect(width / height / aspect).toBeLessThan(1.6);
    // Queues stay to the right of every function that uses them.
    const rightmostFunction = Math.max(
      ...[...result.positions].filter(([id]) => id.startsWith("fn")).map(([, point]) => point.x),
    );
    for (const [id, point] of result.positions) {
      if (id.startsWith("queue")) expect(point.x).toBeGreaterThan(rightmostFunction);
    }
    expectReadable(result, connections);
  });

  it("keeps lines readable for fan out, lines back to an earlier column and a part using itself", () => {
    const centers = columns(["api", 2], ["fn", 30], ["queue", 4], ["db", 1]);
    const connections: Connection[] = [];
    for (let index = 0; index < 30; index += 1) {
      connections.push({ id: `in${index}`, source: `api${index % 2}`, target: `fn${index}` });
      connections.push({ id: `out${index}`, source: `fn${index}`, target: `queue${index % 4}` });
    }
    connections.push({ id: "store", source: "queue0", target: "db0" });
    connections.push({ id: "back", source: "queue1", target: "fn7" });
    connections.push({ id: "far-back", source: "db0", target: "api1" });
    connections.push({ id: "self", source: "fn3", target: "fn3" });
    const result = wrapLayout(centers, connections, aspect, card);
    expect(result).not.toBeNull();
    if (result) expectReadable(result, connections);
  });

  it("does not spread a tall column when the window is taller than it is wide", () => {
    const centers = columns(["fn", 14], ["queue", 1]);
    const connections = [...Array(14).keys()].map((index) => ({
      id: `c${index}`,
      source: `fn${index}`,
      target: "queue0",
    }));
    expect(wrapLayout(centers, connections, 0.3, card)).toBeNull();
  });
});

describe("route drawing", () => {
  it("drops repeated points and points in the middle of a straight stretch", () => {
    expect(
      simplify([
        { x: 0, y: 0 },
        { x: 0, y: 0 },
        { x: 5, y: 0 },
        { x: 10, y: 0 },
        { x: 10, y: 10 },
      ]),
    ).toEqual([
      { x: 0, y: 0 },
      { x: 10, y: 0 },
      { x: 10, y: 10 },
    ]);
  });

  it("draws a path from the first point to the last with rounded corners", () => {
    const path = roundedPath([
      { x: 0, y: 0 },
      { x: 20, y: 0 },
      { x: 20, y: 20 },
    ]);
    expect(path.startsWith("M 0 0")).toBe(true);
    expect(path).toContain("Q 20 0");
    expect(path.endsWith("L 20 20")).toBe(true);
  });
});
