import { expect, test } from "vitest";
import { hasAreas, layoutAreas, otherArea } from "./areas";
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
