import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { CorrectLinks } from "./CorrectLinks";
import {
  applyCorrections,
  type FailureAnswer,
  type GraphData,
  type GraphNode,
  isLinkCorrections,
  type LinkCorrections,
  linkEffect,
  linkProblem,
  linkSentence,
  MAX_LINKS,
} from "./graph";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** The failure test answers with `answer`, and the requests it got are kept. */
function failureTest(answer: FailureAnswer | null = { affected: [], unknown: [] }) {
  const fetch = vi.fn(async (_path: string, init: RequestInit) => {
    void init;
    return answer
      ? new Response(JSON.stringify({ ...answer, total: 5 }), { status: 200 })
      : new Response(JSON.stringify({ detail: "down" }), { status: 503 });
  });
  vi.stubGlobal("fetch", fetch);
  return () =>
    fetch.mock.calls.map(([path, init]) => ({ path, ...JSON.parse(init.body as string) }));
}
const failed = (...ids: string[]): FailureAnswer => ({
  affected: ids.map((id) => ({ node_id: id, status: "failed" })),
  unknown: [],
});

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

test("the effect of a link is what the failure test says about its other end", () => {
  const [needs, sends, placed, unknown] = reading.connections;
  expect(linkEffect(failed("orders", "shop"), needs!, name)).toBe(
    "If Orders stops, Shop stops too.",
  );
  const cut: FailureAnswer = {
    affected: [{ node_id: "shop", status: "unreachable" }],
    unknown: [],
  };
  expect(linkEffect(cut, sends!, name)).toBe("If Front door stops, Shop cannot be reached.");
  const weak: FailureAnswer = { affected: [{ node_id: "shop", status: "degraded" }], unknown: [] };
  expect(linkEffect(weak, placed!, name)).toBe("If Subnet A stops, Shop is weakened.");
  expect(linkEffect({ affected: [], unknown: ["shop"] }, unknown!, name)).toBe(
    "If Odd stops, we cannot tell what happens to Shop.",
  );
  expect(linkEffect({ affected: [], unknown: [] }, sends!, name)).toBe(
    "If Front door stops, Shop keeps working.",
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

test("a link from a part to itself that was read can be removed and saved", () => {
  const loop: GraphData = {
    ...reading,
    connections: [
      ...reading.connections,
      { id: "c9", source: "shop", target: "shop", kind: "needs", evidence: read },
    ],
  };
  const removed = { c9: { source: "shop", target: "shop", kind: "needs", removed: true } } as const;
  expect(isLinkCorrections(removed, loop)).toBe(true);
  expect(isLinkCorrections({ c9: { ...removed.c9, removed: false } }, loop)).toBe(false);
  expect(isLinkCorrections(removed, reading)).toBe(false);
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

test("turning around, removing and choosing a meaning send corrections", async () => {
  const requests = failureTest(failed("shop", "orders", "odd"));
  const onChange = show();
  const items = screen.getAllByRole("listitem");
  fireEvent.click(within(items[0]!).getByRole("button", { name: "Turn around" }));
  expect(onChange).not.toHaveBeenCalled();
  const turn = screen.getByRole("form", { name: "Turn around" });
  expect(within(turn).getByRole("button", { name: "Save direction" })).toHaveProperty(
    "disabled",
    true,
  );
  expect(
    await within(turn).findByText("Orders needs Shop. If Shop stops, Orders stops too."),
  ).toBeTruthy();
  expect(requests()[0]).toMatchObject({
    path: "/api/stress/failure",
    failure: { type: "node", value: "shop" },
  });
  expect(requests()[0]?.graph.connections).toContainEqual(
    expect.objectContaining({ id: "c1", source: "orders", target: "shop", kind: "needs" }),
  );
  fireEvent.click(within(turn).getByRole("button", { name: "Save direction" }));
  expect(onChange).toHaveBeenLastCalledWith(
    "c1",
    { source: "orders", target: "shop", kind: "needs" },
    "Turned around: Orders needs Shop. If Shop stops, Orders stops too.",
  );
  expect(document.activeElement?.textContent).toBe("Links");
  fireEvent.click(within(items[1]!).getByRole("button", { name: "Remove" }));
  expect(onChange).toHaveBeenLastCalledWith(
    "c2",
    { source: "door", target: "shop", kind: "sends_to", removed: true },
    expect.stringContaining("Removed: Front door sends requests to Shop."),
  );
  fireEvent.click(within(items[3]!).getByRole("button", { name: "What does it mean?" }));
  const meaning = screen.getByRole("group", { name: "What does it mean?" });
  expect(document.activeElement).toBe(within(meaning).getAllByRole("radio")[0]);
  expect(
    within(meaning)
      .getAllByRole("radio")
      .map((radio) => radio.parentElement?.textContent),
  ).toEqual(["Shop cannot work without Odd", "Shop sends requests to Odd", "Shop runs inside Odd"]);
  fireEvent.click(within(meaning).getByLabelText("Shop cannot work without Odd"));
  expect(await screen.findByText("If Odd stops, Shop stops too.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save meaning" }));
  expect(onChange).toHaveBeenLastCalledWith(
    "c4",
    { source: "shop", target: "odd", kind: "needs" },
    "Changed: Shop needs Odd. If Odd stops, Shop stops too.",
  );
  expect(document.activeElement?.textContent).toBe("Links");
});

test("when the failure test cannot answer, the effect says so and saving claims nothing", async () => {
  failureTest(null);
  const onChange = show();
  fireEvent.click(screen.getAllByRole("button", { name: "Turn around" })[0]!);
  expect(
    await screen.findByText(
      "Orders needs Shop. We could not work out what this changes. You can still save it.",
    ),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save direction" }));
  expect(onChange).toHaveBeenLastCalledWith(
    "c1",
    { source: "orders", target: "shop", kind: "needs" },
    "Turned around: Orders needs Shop.",
  );
});

test("undoing a correction refuses to make the same link twice", () => {
  const onChange = show({
    c1: { source: "orders", target: "shop", kind: "needs" },
    "link-added-1": { source: "shop", target: "orders", kind: "sends_to" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Undo correction" }));
  expect(onChange).not.toHaveBeenCalled();
  expect(screen.getByRole("alert").textContent).toBe(
    "Shop is already linked to Orders. Change what that link means instead.",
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

test("adding a link asks for meaning, direction and part, and refuses the same link twice", async () => {
  failureTest(failed("shop", "orders"));
  const onChange = show();
  fireEvent.click(screen.getByRole("button", { name: "Add a link" }));
  expect(document.activeElement).toBe(
    screen.getByLabelText("Shop cannot work without the other part"),
  );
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
  expect(
    await screen.findByText("Orders needs Shop. If Shop stops, Orders stops too."),
  ).toBeTruthy();
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Save link" })).toHaveProperty("disabled", false),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save link" }));
  expect(onChange).toHaveBeenLastCalledWith(
    null,
    { source: "orders", target: "shop", kind: "needs" },
    "Added: Orders needs Shop. If Shop stops, Orders stops too.",
  );
});

test("a saved design with a long link ID that was read opens again", () => {
  const long = "x".repeat(300);
  const graph: GraphData = {
    ...reading,
    connections: [{ ...reading.connections[0]!, id: long }],
  };
  const links = { [long]: { source: "orders", target: "shop", kind: "needs" } } as const;
  expect(isLinkCorrections(links, graph)).toBe(true);
  expect(isLinkCorrections(links, reading)).toBe(false);
});

test("the meaning of a link from a part to itself cannot be changed", () => {
  const loop: GraphData = {
    ...reading,
    connections: [{ id: "c9", source: "shop", target: "shop", kind: "needs", evidence: read }],
  };
  const onChange = vi.fn();
  render(
    <CorrectLinks
      node={reading.nodes[0]!}
      graph={loop}
      reading={loop.connections}
      corrections={{}}
      name={name}
      onChange={onChange}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "What does it mean?" }));
  expect(screen.queryByRole("group", { name: "What does it mean?" })).toBeNull();
  expect(screen.getByRole("alert").textContent).toBe("A part cannot be linked to itself.");
  expect(onChange).not.toHaveBeenCalled();
});

test("the meaning of one of two links between the same parts cannot be changed", () => {
  const two: GraphData = {
    ...reading,
    connections: [
      { id: "c1", source: "shop", target: "orders", kind: "needs", evidence: read },
      { id: "c9", source: "shop", target: "orders", kind: "unknown", evidence: read },
    ],
  };
  const onChange = vi.fn();
  render(
    <CorrectLinks
      node={reading.nodes[0]!}
      graph={two}
      reading={two.connections}
      corrections={{}}
      name={name}
      onChange={onChange}
    />,
  );
  fireEvent.click(screen.getAllByRole("button", { name: "What does it mean?" })[1]!);
  expect(screen.queryByRole("group", { name: "What does it mean?" })).toBeNull();
  expect(screen.getByRole("alert").textContent).toBe(
    "Shop is linked to Orders twice. Remove one of the two links first.",
  );
  expect(onChange).not.toHaveBeenCalled();
  const changed = { c9: { source: "shop", target: "orders", kind: "needs" } } as const;
  expect(isLinkCorrections(changed, two)).toBe(false);
});

test("a meaning is checked again when the graph changes while the form is open", () => {
  failureTest();
  const onChange = vi.fn();
  const props = {
    node: reading.nodes[0]!,
    reading: reading.connections,
    corrections: {},
    name,
    onChange,
  };
  const { rerender } = render(<CorrectLinks {...props} graph={reading} />);
  fireEvent.click(screen.getAllByRole("button", { name: "What does it mean?" })[0]!);
  const second = { id: "c9", source: "shop", target: "orders", kind: "needs", evidence: read };
  const added = { ...reading, connections: [...reading.connections, second] } as GraphData;
  rerender(<CorrectLinks {...props} graph={added} />);
  expect(screen.getByRole("alert").textContent).toBe(
    "Shop is linked to Orders twice. Remove one of the two links first.",
  );
  fireEvent.click(screen.getByLabelText("Shop sends requests to Orders"));
  expect(screen.getByRole("button", { name: "Save meaning" })).toHaveProperty("disabled", true);
  fireEvent.submit(screen.getByRole("group", { name: "What does it mean?" }).closest("form")!);
  expect(onChange).not.toHaveBeenCalled();
});

test("turning around is checked again when the graph changes while the form is open", async () => {
  failureTest();
  const onChange = vi.fn();
  const props = {
    node: reading.nodes[0]!,
    reading: reading.connections,
    corrections: {},
    name,
    onChange,
  };
  const { rerender } = render(<CorrectLinks {...props} graph={reading} />);
  fireEvent.click(screen.getAllByRole("button", { name: "Turn around" })[0]!);
  const added = applyCorrections(
    reading,
    {},
    {
      "link-added-1": { source: "orders", target: "shop", kind: "sends_to" },
    },
  );
  rerender(<CorrectLinks {...props} graph={added} />);
  const turn = screen.getByRole("form", { name: "Turn around" });
  expect(within(turn).getByRole("alert").textContent).toBe(
    "Orders is already linked to Shop. Change what that link means instead.",
  );
  const save = within(turn).getByRole("button", { name: "Save direction" });
  expect(save).toHaveProperty("disabled", true);
  fireEvent.submit(turn);
  expect(onChange).not.toHaveBeenCalled();
});

test("a part with the ID other is named apart from the part not yet chosen", () => {
  const other = { ...reading.nodes[0]!, id: "other" };
  render(
    <CorrectLinks
      node={other}
      graph={{ nodes: [other, ...reading.nodes.slice(1)], connections: [] }}
      reading={[]}
      corrections={{}}
      name={(id) => (id === "other" ? "Shop" : name(id))}
      onChange={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Add a link" }));
  expect(screen.getByLabelText("Shop cannot work without the other part")).toBeTruthy();
  fireEvent.click(screen.getByLabelText("From the other part to Shop"));
  expect(screen.getByLabelText("the other part cannot work without Shop")).toBeTruthy();
});

test("a saved design whose corrections link the same two parts twice does not open", () => {
  const twice = { c1: { source: "door", target: "shop", kind: "needs" } } as const;
  expect(isLinkCorrections(twice, reading)).toBe(false);
  const added = {
    "link-added-1": { source: "door", target: "orders", kind: "needs" },
    "link-added-2": { source: "door", target: "orders", kind: "sends_to" },
  } as const;
  expect(isLinkCorrections(added, reading)).toBe(false);
  expect(
    isLinkCorrections(
      { ...twice, c2: { source: "door", target: "shop", kind: "sends_to", removed: true } },
      reading,
    ),
  ).toBe(true);
});

test("a full design refuses an added or restored link but allows corrections", () => {
  const full: GraphData = {
    ...reading,
    connections: [
      ...reading.connections,
      ...Array.from({ length: MAX_LINKS - reading.connections.length }, (_, index) => ({
        id: `extra-${index}`,
        source: "odd",
        target: "subnet",
        evidence: read,
      })),
    ],
  };
  const limit = "A design can have at most 5,000 links. Remove one first.";
  expect(linkProblem(full, { source: "door", target: "orders" }, name)).toBe(limit);
  expect(linkProblem(full, { id: "c1", source: "orders", target: "shop" }, name)).toBe("");
  const added = { "link-added-1": { source: "door", target: "orders", kind: "needs" } } as const;
  expect(isLinkCorrections(added, full)).toBe(false);
  const swapped = {
    ...added,
    c2: { source: "door", target: "shop", kind: "sends_to", removed: true },
  } as const;
  expect(isLinkCorrections(swapped, full)).toBe(true);

  const onChange = vi.fn();
  const links: LinkCorrections = {
    c2: { source: "door", target: "shop", kind: "sends_to", removed: true },
    "link-added-1": { source: "door", target: "orders", kind: "needs" },
  };
  render(
    <CorrectLinks
      node={reading.nodes[0]!}
      graph={applyCorrections(full, {}, links)}
      reading={full.connections}
      corrections={links}
      name={name}
      onChange={onChange}
    />,
  );
  const removed = screen.getByRole("list", { name: "Removed links" });
  fireEvent.click(within(removed).getByRole("button", { name: "Restore" }));
  expect(onChange).not.toHaveBeenCalled();
  expect(screen.getByRole("alert").textContent).toBe(limit);
});
