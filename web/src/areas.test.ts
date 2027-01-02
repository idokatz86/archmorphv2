import { expect, test } from "vitest";
import {
  arrowHalf,
  arrowLength,
  hasAreas,
  layoutAreas,
  nameBox,
  otherArea,
  routeAreas,
} from "./areas";
import type { GraphConnection, GraphNode } from "./graph";

const card = { width: 200, height: 70 };
const node = (id: string, area?: string) => ({ id, name: id, area }) as GraphNode;
const link = (source: string, target: string) =>
  ({ id: source + target, source, target, kind: "sends_to" }) as GraphConnection;

const nodes = [
  node("db", "Data"),
  node("web", "Apps"),
  node("api", "Apps"),
  node("job", "Apps"),
  node("x"),
];
const links = [link("web", "api"), link("api", "db"), link("db", "x")];

test("draws areas only for a design that has them", () => {
  expect(hasAreas(nodes)).toBe(true);
  expect(hasAreas([node("a", "One"), node("b", "One")])).toBe(false);
  expect(hasAreas([node("a", "One"), node("b", "Two"), node("c"), node("d")])).toBe(false);
});

test.each([
  ["a wide window", 3, false],
  ["a phone", 0.5, true],
])("keeps every part inside its own area, without overlaps, in %s", (_name, aspect, phone) => {
  const { positions, boxes } = layoutAreas(nodes, links, card, aspect, phone);
  // Areas follow the requests; parts without an area come last.
  expect(boxes.map((box) => box.name)).toEqual(["Apps", "Data", otherArea]);
  for (const part of nodes) {
    const at = positions.get(part.id);
    const inside = boxes.filter(
      (box) =>
        at &&
        at.x >= box.x &&
        at.y >= box.y &&
        at.x + card.width <= box.x + box.width &&
        at.y + card.height <= box.y + box.height,
    );
    expect(inside.map((box) => box.name)).toEqual([part.area ?? otherArea]);
  }
  const cards = [...positions.values()];
  for (const [index, a] of cards.entries())
    for (const b of cards.slice(index + 1))
      expect(Math.abs(a.x - b.x) >= card.width || Math.abs(a.y - b.y) >= card.height).toBe(true);
  if (phone) expect(new Set(boxes.map((box) => box.x)).size).toBe(1);
});

test("leaves room below each card for marks on a second line", () => {
  const below = 12;
  for (const phone of [false, true]) {
    const tight = layoutAreas(nodes, links, card, 3, phone);
    const { positions, boxes } = layoutAreas(nodes, links, card, 3, phone, below);
    const cards = [...positions.values()];
    for (const [index, a] of cards.entries())
      for (const b of cards.slice(index + 1))
        if (Math.abs(a.x - b.x) < card.width)
          expect(Math.abs(a.y - b.y)).toBeGreaterThanOrEqual(card.height + 24 + below);
    for (const part of nodes) {
      const at = positions.get(part.id);
      const box = boxes.find((item) => item.name === (part.area ?? otherArea));
      if (!at || !box) throw new Error("missing");
      expect(box.y + box.height - (at.y + card.height)).toBeGreaterThanOrEqual(20 + below);
    }
    expect(boxes.map((box) => box.height)).not.toEqual(tight.boxes.map((box) => box.height));
  }
});

/** A design of `parts` parts in `groups` areas with `links` links, the same on every run. */
function design(parts: number, groups: number, links: number) {
  let seed = parts * 7919 + links;
  const random = () => {
    seed = (seed * 48271) % 2147483647;
    return seed / 2147483647;
  };
  const items = Array.from({ length: parts }, (_, place) =>
    node(`p${place}`, `Area ${place % groups}`),
  );
  const pairs = new Set<string>();
  const connections: GraphConnection[] = [];
  while (connections.length < links) {
    const a = Math.floor(random() * parts);
    const b = Math.floor(random() * parts);
    const key = `${Math.min(a, b)}-${Math.max(a, b)}`;
    if (a === b || pairs.has(key)) continue;
    pairs.add(key);
    connections.push(link(`p${Math.min(a, b)}`, `p${Math.max(a, b)}`));
  }
  return [items, connections] as const;
}

type Segment = { line: string; a: { x: number; y: number }; b: { x: number; y: number } };

test.each([
  ["a small design", nodes, links],
  ["a design with 14 parts", ...design(14, 4, 18)],
  ["a design with 40 parts and 60 links", ...design(40, 7, 60)],
] as [string, GraphNode[], GraphConnection[]][])(
  "lines in %s keep clear of cards, names and each other",
  (_name, parts, lines) => {
    for (const [aspect, phone] of [
      [2.2, false],
      [0.5, true],
    ] as const) {
      const size = phone ? { width: 192, height: 80 } : { width: 224, height: 80 };
      const { positions, boxes } = layoutAreas([...parts], [...lines], size, aspect, phone);
      const routes = routeAreas(positions, boxes, [...lines], size);
      expect(routes.size).toBe(lines.length);

      const blocks = [
        ...[...positions.values()].map((at) => ({ ...at, ...size })),
        ...boxes.map(nameBox),
      ];
      const segments: Segment[] = [];
      for (const { id, source, target } of lines) {
        const points = routes.get(id) ?? [];
        const from = positions.get(source);
        const to = positions.get(target);
        const first = points[0];
        const last = points.at(-1);
        // A line starts on a side of its first card and ends on a side of its second.
        expect([from?.x, (from?.x ?? 0) + size.width]).toContain(first?.x);
        expect(first?.y).toBeGreaterThan(from?.y ?? 0);
        expect(first?.y).toBeLessThan((from?.y ?? 0) + size.height);
        expect([to?.x, (to?.x ?? 0) + size.width]).toContain(last?.x);
        expect(last?.y).toBeGreaterThan(to?.y ?? 0);
        expect(last?.y).toBeLessThan((to?.y ?? 0) + size.height);
        points.slice(1).forEach((b, place) => {
          const a = points[place] as { x: number; y: number };
          expect(a.x === b.x || a.y === b.y).toBe(true);
          segments.push({ line: id, a, b });
        });
      }

      // No line runs behind or across any card, nor through the name of an area.
      for (const { a, b } of segments)
        for (const block of blocks) {
          const across =
            Math.min(a.x, b.x) < block.x + block.width &&
            Math.max(a.x, b.x) > block.x &&
            Math.min(a.y, b.y) < block.y + block.height &&
            Math.max(a.y, b.y) > block.y;
          expect(across).toBe(false);
        }

      // Lines that share a gap keep a visible distance; they only cross.
      const gap = 6;
      for (const [place, one] of segments.entries())
        for (const other of segments.slice(place + 1)) {
          if (one.line === other.line) continue;
          const flat = (s: Segment) => s.a.y === s.b.y;
          if (flat(one) !== flat(other)) {
            // Where lines cross, each passes through; neither ends or turns at the other.
            const [h, v] = flat(one) ? [one, other] : [other, one];
            const meets =
              v.a.x >= Math.min(h.a.x, h.b.x) &&
              v.a.x <= Math.max(h.a.x, h.b.x) &&
              h.a.y >= Math.min(v.a.y, v.b.y) &&
              h.a.y <= Math.max(v.a.y, v.b.y);
            const inside =
              v.a.x > Math.min(h.a.x, h.b.x) &&
              v.a.x < Math.max(h.a.x, h.b.x) &&
              h.a.y > Math.min(v.a.y, v.b.y) &&
              h.a.y < Math.max(v.a.y, v.b.y);
            expect(!meets || inside).toBe(true);
            continue;
          }
          const along = flat(one) ? "x" : "y";
          const across = flat(one) ? "y" : "x";
          const overlap =
            Math.min(
              Math.max(one.a[along], one.b[along]),
              Math.max(other.a[along], other.b[along]),
            ) -
            Math.max(
              Math.min(one.a[along], one.b[along]),
              Math.min(other.a[along], other.b[along]),
            );
          if (overlap >= 0)
            expect(Math.abs(one.a[across] - other.a[across])).toBeGreaterThanOrEqual(gap);
        }

      // An arrow is drawn at the end of the last segment. It fits on that segment before any
      // turn, and neither another arrow nor another line (2 px wide) touches it.
      type Box = { left: number; right: number; top: number; bottom: number };
      const arrows = lines.map(({ id }) => {
        const points = routes.get(id) ?? [];
        const end = points.at(-1) ?? { x: 0, y: 0 };
        const before = points.at(-2) ?? end;
        expect(Math.hypot(end.x - before.x, end.y - before.y)).toBeGreaterThanOrEqual(
          arrowLength + 2,
        );
        const dx = Math.sign(end.x - before.x);
        const dy = Math.sign(end.y - before.y);
        const back = { x: end.x - dx * arrowLength, y: end.y - dy * arrowLength };
        return {
          line: id,
          left: Math.min(end.x, back.x) - (dy ? arrowHalf : 0),
          right: Math.max(end.x, back.x) + (dy ? arrowHalf : 0),
          top: Math.min(end.y, back.y) - (dx ? arrowHalf : 0),
          bottom: Math.max(end.y, back.y) + (dx ? arrowHalf : 0),
        };
      });
      const touch = (a: Box, b: Box) =>
        a.left <= b.right && b.left <= a.right && a.top <= b.bottom && b.top <= a.bottom;
      for (const [place, arrow] of arrows.entries()) {
        for (const other of arrows.slice(place + 1)) expect(touch(arrow, other)).toBe(false);
        for (const { line, a, b } of segments)
          if (line !== arrow.line)
            expect(
              touch(arrow, {
                left: Math.min(a.x, b.x) - 1,
                right: Math.max(a.x, b.x) + 1,
                top: Math.min(a.y, b.y) - 1,
                bottom: Math.max(a.y, b.y) + 1,
              }),
            ).toBe(false);
      }
    }
  },
);

// It takes 10 to 20 ms. Shared CI machines are slow, so only a much slower program fails.
test("lays out and routes 40 parts with 60 links fast", () => {
  const [items, connections] = design(40, 7, 60);
  const size = { width: 224, height: 80 };
  const run = () => {
    const { positions, boxes } = layoutAreas(items, connections, size, 2.2, false);
    return routeAreas(positions, boxes, connections, size);
  };
  run();
  // The best of five runs, after a first run that warms up the JavaScript engine.
  const times = Array.from({ length: 5 }, () => {
    const start = performance.now();
    run();
    return performance.now() - start;
  }).sort((a, b) => a - b);
  console.info(`40 parts, 60 links: ${times.map((time) => time.toFixed(1)).join(", ")} ms`);
  expect(times[0]).toBeLessThan(250);
});
