import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { CorrectLinks } from "./CorrectLinks";
import {
  applyCorrections,
  type GraphData,
  type GraphNode,
  isLinkCorrections,
  type LinkCorrections,
  linkEffect,
  linkProblem,
  linkSentence,
} from "./graph";

afterEach(cleanup);

const part = (id: string, name: string, kind = "aws_ecs_service"): GraphNode => ({
  id,
  name,
  kind,
  provider: "aws",
  region: null,
  evidence: { source: "main.tf", status: "observed" },
});
const read = { source: "main.tf", status: "observed" } as const;

const reading: GraphData = {
  nodes: [
    part("shop", "Shop"),
    part("orders", "Orders", "aws_db_instance"),
    part("door", "Front door", "aws_lb"),
    part("subnet", "Subnet A", "aws_subnet"),
    part("odd", "Odd"),
  ],
  connections: [
    { id: "c1", source: "shop", target: "orders", kind: "needs", evidence: read },
    { id: "c2", source: "door", target: "shop", kind: "sends_to", evidence: read },
    { id: "c3", source: "shop", target: "subnet", kind: "placed_in", evidence: read },
    { id: "c4", source: "shop", target: "odd", kind: "unknown", evidence: read },
  ],
};
const names = new Map(reading.nodes.map((node) => [node.id, node.name]));
const name = (id: string) => names.get(id) ?? id;

test("a link reads as a sentence that follows its meaning", () => {
  expect(reading.connections.map((link) => linkSentence(link, name))).toEqual([
    "Shop needs Orders",
    "Front door sends requests to Shop",
    "Shop is placed in Subnet A",
    "Shop is linked to Odd. We do not know why.",
  ]);
  expect(linkSentence({ source: "shop", target: "orders" }, name)).toBe("Shop needs Orders");
});

test("the effect of a link follows the failure rules", () => {
  const [needs, sends, placed, unknown] = reading.connections;
  expect(linkEffect(reading, needs!, name)).toBe("If Orders stops, Shop stops too.");
  expect(linkEffect(reading, sends!, name)).toBe("If Front door stops, Shop cannot be reached.");
  expect(linkEffect(reading, placed!, name)).toBe("If Subnet A stops, Shop stops too.");
  expect(linkEffect(reading, unknown!, name)).toBe(
    "If Odd stops, we cannot tell what happens to Shop.",
  );
  // Another sender keeps the part reachable, and another subnet keeps it running.
  const more: GraphData = {
    nodes: [
      ...reading.nodes,
      part("door2", "Back door", "aws_lb"),
      part("sub2", "B", "aws_subnet"),
    ],
    connections: [
      ...reading.connections,
      { id: "c5", source: "door2", target: "shop", kind: "sends_to", evidence: read },
      { id: "c6", source: "shop", target: "sub2", kind: "placed_in", evidence: read },
    ],
  };
  expect(linkEffect(more, sends!, name)).toBe(
    "If Front door stops, Shop is weakened. door2 also sends requests to it.",
  );
  expect(linkEffect(more, placed!, name)).toBe(
    "If Subnet A stops, Shop is weakened. It is also placed in sub2.",
  );
});

test("the same link twice and a link to itself are refused", () => {
  expect(linkProblem(reading, { source: "shop", target: "shop" }, name)).toBe(
    "A part cannot be linked to itself.",
  );
  expect(linkProblem(reading, { source: "shop", target: "orders", kind: "sends_to" }, name)).toBe(
    "Shop is already linked to Orders. Change what that link means instead.",
  );
  expect(linkProblem(reading, { id: "c1", source: "shop", target: "orders" }, name)).toBe("");
});

test("corrected links are stated, removed links leave, added links join", () => {
  const links: LinkCorrections = {
    c1: { source: "orders", target: "shop", kind: "needs" },
    c2: { source: "door", target: "shop", kind: "sends_to", removed: true },
    c4: { source: "shop", target: "odd", kind: "needs" },
    "link-added-1": { source: "door", target: "orders", kind: "sends_to" },
  };
  const graph = applyCorrections(reading, {}, links);
  expect(graph.connections.map((link) => [link.id, linkSentence(link, name)])).toEqual([
    ["c1", "Orders needs Shop"],
    ["c3", "Shop is placed in Subnet A"],
    ["c4", "Shop needs Odd"],
    ["link-added-1", "Front door sends requests to Orders"],
  ]);
  expect(graph.connections.find((link) => link.id === "c4")).toMatchObject({
    kind_status: "stated",
    evidence: { status: "stated" },
  });
  expect(reading.connections[0]?.source).toBe("shop");
  expect(isLinkCorrections(links, reading)).toBe(true);
  expect(isLinkCorrections({ x: { source: "shop", target: "shop", kind: "needs" } }, reading)).toBe(
    false,
  );
  expect(isLinkCorrections({ x: { source: "shop", target: "gone", kind: "needs" } }, reading)).toBe(
    false,
  );
  expect(
    isLinkCorrections({ shop: { source: "shop", target: "odd", kind: "needs" } }, reading),
  ).toBe(false);
});

function show(links: LinkCorrections = {}, onChange = vi.fn()) {
  render(
    <CorrectLinks
      node={reading.nodes[0]!}
      graph={applyCorrections(reading, {}, links)}
      reading={reading.connections}
      corrections={links}
      name={name}
      onChange={onChange}
    />,
  );
  return onChange;
}

test("the panel lists links with their actions, the unknown meaning first", () => {
  show();
  const list = screen.getByRole("list", { name: "Links" });
  const items = within(list).getAllByRole("listitem");
  expect(items.map((item) => item.querySelector(".link-sentence")?.textContent)).toEqual([
    "Shop needs Orders.",
    "Front door sends requests to Shop.",
    "Shop is placed in Subnet A.",
    "Shop is linked to Odd. We do not know why.",
  ]);
  expect(
    within(items[0]!)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual(["Turn around", "Remove", "What does it mean?"]);
  expect(within(items[3]!).getAllByRole("button")[0]?.textContent).toBe("What does it mean?");
});

test("turning around, removing and choosing a meaning send corrections", () => {
  const onChange = show();
  const items = screen.getAllByRole("listitem");
  fireEvent.click(within(items[0]!).getByRole("button", { name: "Turn around" }));
  expect(onChange).toHaveBeenLastCalledWith(
    "c1",
    { source: "orders", target: "shop", kind: "needs" },
    "Turned around: Orders needs Shop. If Shop stops, Orders stops too.",
  );
  fireEvent.click(within(items[1]!).getByRole("button", { name: "Remove" }));
  expect(onChange).toHaveBeenLastCalledWith(
    "c2",
    { source: "door", target: "shop", kind: "sends_to", removed: true },
    expect.stringContaining("Removed: Front door sends requests to Shop."),
  );
  fireEvent.click(within(items[3]!).getByRole("button", { name: "What does it mean?" }));
  const meaning = screen.getByRole("group", { name: "What does it mean?" });
  expect(
    within(meaning)
      .getAllByRole("radio")
      .map((radio) => radio.parentElement?.textContent),
  ).toEqual(["Shop cannot work without Odd", "Shop sends requests to Odd", "Shop runs inside Odd"]);
  fireEvent.click(within(meaning).getByLabelText("Shop cannot work without Odd"));
  expect(screen.getByText("If Odd stops, Shop stops too.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save meaning" }));
  expect(onChange).toHaveBeenLastCalledWith(
    "c4",
    { source: "shop", target: "odd", kind: "needs" },
    "Changed: Shop needs Odd. If Odd stops, Shop stops too.",
  );
});

test("a corrected link shows the reading and can be undone; a removed link can be restored", () => {
  const onChange = show({
    c1: { source: "orders", target: "shop", kind: "needs" },
    c2: { source: "door", target: "shop", kind: "sends_to", removed: true },
  });
  expect(screen.getByText("Stated by you. Read before as: Shop needs Orders.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Undo correction" }));
  expect(onChange).toHaveBeenLastCalledWith("c1", null, expect.any(String));
  const removed = screen.getByRole("list", { name: "Removed links" });
  expect(within(removed).getByText("Front door sends requests to Shop.")).toBeTruthy();
  fireEvent.click(within(removed).getByRole("button", { name: "Restore" }));
  expect(onChange).toHaveBeenLastCalledWith(
    "c2",
    { source: "door", target: "shop", kind: "sends_to" },
    "Restored: Front door sends requests to Shop.",
  );
});

test("adding a link asks for meaning, direction and part, and refuses the same link twice", () => {
  const onChange = show();
  fireEvent.click(screen.getByRole("button", { name: "Add a link" }));
  fireEvent.click(screen.getByRole("button", { name: "Save link" }));
  expect(screen.getByRole("alert").textContent).toBe("Choose what the link means.");
  fireEvent.click(screen.getByLabelText("Shop cannot work without the other part"));
  fireEvent.change(screen.getByLabelText("Search parts"), { target: { value: "ord" } });
  fireEvent.click(screen.getByLabelText("Orders"));
  expect(screen.getByRole("alert").textContent).toBe(
    "Shop is already linked to Orders. Change what that link means instead.",
  );
  fireEvent.click(screen.getByLabelText("From Orders to Shop"));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("Orders needs Shop. If Shop stops, Orders stops too.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save link" }));
  expect(onChange).toHaveBeenLastCalledWith(
    null,
    { source: "orders", target: "shop", kind: "needs" },
    "Added: Orders needs Shop. If Shop stops, Orders stops too.",
  );
});
