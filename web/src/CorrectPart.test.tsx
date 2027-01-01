import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { CorrectPart } from "./CorrectPart";
import {
  applyCorrections,
  capabilityMap,
  type GraphData,
  type GraphNode,
  isCorrections,
  isGraph,
} from "./graph";

afterEach(cleanup);

const reading: GraphData = {
  nodes: [
    {
      id: "vm",
      name: "web",
      kind: "azurerm_windows_virtual_machine",
      provider: "azure",
      region: null,
      evidence: { source: "main.tf:3", status: "observed" },
    },
    {
      id: "odd",
      name: "odd",
      kind: "custom_thing",
      provider: "other",
      region: null,
      evidence: { source: "picture", status: "inferred" },
    },
  ],
  connections: [],
};

const catalog = capabilityMap({
  capabilities: [
    {
      name: "virtual_machine",
      services: {
        azure: {
          name: "Azure Virtual Machines",
          terraform_type: "azurerm_linux_virtual_machine",
          other_types: ["azurerm_windows_virtual_machine"],
        },
      },
    },
    { name: "queue", services: { aws: { name: "Amazon SQS", terraform_type: "aws_sqs_queue" } } },
  ],
  products: [],
});

test("corrections sit on top of the reading, which is never changed", () => {
  const before = structuredClone(reading);
  const corrected = applyCorrections(reading, {
    vm: { name: "jobs", kind: "aws_sqs_queue", provider: "aws" },
  });
  expect(reading).toEqual(before);
  expect(corrected.nodes[0]).toMatchObject({
    id: "vm",
    name: "jobs",
    kind: "aws_sqs_queue",
    provider: "aws",
    evidence: { status: "stated" },
  });
  expect(corrected.nodes[1]).toBe(reading.nodes[1]);
  expect(isGraph(corrected)).toBe(true);
});

test("saved corrections must name a part of the reading and only a name, a type and a cloud", () => {
  const ok = { name: "jobs", kind: "unknown", provider: "azure" };
  expect(isCorrections({ vm: ok }, reading)).toBe(true);
  expect(isCorrections({}, null)).toBe(true);
  expect(isCorrections({ gone: ok }, reading)).toBe(false);
  expect(isCorrections({ vm: { ...ok, name: " " } }, reading)).toBe(false);
  expect(isCorrections({ vm: { name: "a", kind: "b" } }, reading)).toBe(false);
  expect(isCorrections({ vm: { ...ok, provider: "moon" } }, reading)).toBe(false);
  expect(isCorrections({ vm: { ...ok, region: "x" } }, reading)).toBe(false);
  expect(isCorrections({ vm: { ...ok, name: "a".repeat(201) } }, reading)).toBe(false);
  expect(isCorrections([], reading)).toBe(false);
});

test("a corrected name keeps a type the catalog lists under another name", () => {
  const onSave = vi.fn();
  render(
    <CorrectPart
      node={reading.nodes[0] as GraphNode}
      catalog={catalog}
      onSave={onSave}
      onCancel={vi.fn()}
    />,
  );
  expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Name" }));
  expect(
    (screen.getByRole("radio", { name: "Azure Virtual Machines" }) as HTMLInputElement).checked,
  ).toBe(true);
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: " api " } });
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  expect(onSave).toHaveBeenCalledWith({
    name: "api",
    kind: "azurerm_windows_virtual_machine",
    provider: "azure",
  });
});

test("the type is searched and chosen from the catalog, or something else", () => {
  const onSave = vi.fn();
  render(
    <CorrectPart
      node={reading.nodes[1] as GraphNode}
      catalog={catalog}
      onSave={onSave}
      onCancel={vi.fn()}
    />,
  );
  expect((screen.getByRole("radio", { name: "Something else" }) as HTMLInputElement).checked).toBe(
    true,
  );
  fireEvent.change(screen.getByRole("searchbox", { name: "Search products" }), {
    target: { value: "sqs" },
  });
  expect(screen.queryByRole("radio", { name: "Azure Virtual Machines" })).toBeNull();
  fireEvent.click(screen.getByRole("radio", { name: "Amazon SQS" }));
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  // A product of another cloud moves the part to that cloud.
  expect(onSave).toHaveBeenLastCalledWith({ name: "odd", kind: "aws_sqs_queue", provider: "aws" });

  fireEvent.click(screen.getByRole("radio", { name: "Something else" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  expect(screen.getByText("Enter a name for this part.")).toBeTruthy();
  expect(onSave).toHaveBeenCalledTimes(1);
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "even" } });
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  // "Something else" keeps the cloud as it was read.
  expect(onSave).toHaveBeenLastCalledWith({
    name: "even",
    kind: "custom_thing",
    provider: "other",
  });
});

const databases = capabilityMap(
  JSON.parse(readFileSync("../server/src/archmorph/catalog.json", "utf8")),
);
/** Correct a database: open the form, pick a product if one is given, and save. */
function correctDatabase(node: GraphNode, product?: string) {
  const onSave = vi.fn();
  render(<CorrectPart node={node} catalog={databases} onSave={onSave} onCancel={() => {}} />);
  const checked = screen.queryByRole("radio", { checked: true })?.closest("label")?.textContent;
  if (product) fireEvent.click(screen.getByRole("radio", { name: product }));
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  const correction = onSave.mock.lastCall?.[0];
  const graph = { nodes: [node], connections: [] };
  expect(isCorrections({ db: correction }, graph)).toBe(true);
  const [corrected] = applyCorrections(graph, { db: correction }).nodes;
  const engine = corrected?.settings?.map(({ name, value }) => [name, value]);
  cleanup();
  return { checked, kind: corrected?.kind, settings: engine };
}
const database = (engine: string | null, version = "8.0"): GraphNode => ({
  id: "db",
  name: "orders",
  kind: "aws_db_instance",
  provider: "aws",
  region: null,
  settings: [
    { name: "engine", value: engine, source: "main.tf:2" },
    { name: "engine_version", value: version, source: "main.tf:3" },
  ],
  evidence: { source: "main.tf:1", status: "observed" },
});

test("a database keeps what the file says when only its name is corrected", () => {
  for (const [engine, checked] of [
    ["mysql", "Amazon RDS for MySQL"],
    ["oracle-ee", "Amazon RDS for Oracle"],
    ["mysql-fork", undefined],
    [null, undefined],
  ] as const) {
    expect(correctDatabase(database(engine))).toEqual({
      checked,
      kind: "aws_db_instance",
      settings: [
        ["engine", engine],
        ["engine_version", "8.0"],
      ],
    });
  }
});

test("choosing another database changes its engine and drops the old version", () => {
  for (const engine of ["mysql", "postgresql", null]) {
    expect(correctDatabase(database(engine), "Amazon RDS for PostgreSQL")).toMatchObject({
      kind: "aws_db_instance",
      settings: [["engine", "postgres"]],
    });
  }
  expect(correctDatabase(database("mysql-fork"), "Amazon RDS for MySQL").settings).toEqual([
    ["engine", "mysql"],
  ]);
  expect(
    correctDatabase(database("mysql"), "Azure Database for PostgreSQL Flexible Server"),
  ).toMatchObject({ kind: "azurerm_postgresql_flexible_server", settings: [] });
});

test("a type that nobody touched stays, even when the products arrive late", () => {
  const onSave = vi.fn();
  const node = reading.nodes[0] as GraphNode;
  const props = { node, onSave, onCancel: () => {} };
  const { rerender } = render(<CorrectPart {...props} catalog={new Map()} />);
  rerender(<CorrectPart {...props} catalog={catalog} />);
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  expect(onSave.mock.lastCall?.[0]).toMatchObject({ kind: node.kind, provider: "azure" });
});

test("a person adds and removes marks; an added mark is stated, a kept guess stays a guess", () => {
  const guessed: GraphData = {
    ...reading,
    nodes: [
      {
        ...(reading.nodes[0] as GraphNode),
        marks: [
          { name: "way_out", evidence: { source: "Guessed from the type.", status: "inferred" } },
          { name: "open_to_outsiders", evidence: { source: "main.tf:3", status: "observed" } },
        ],
      },
      reading.nodes[1] as GraphNode,
    ],
  };
  const onSave = vi.fn();
  render(
    <CorrectPart
      node={guessed.nodes[0] as GraphNode}
      catalog={catalog}
      onSave={onSave}
      onCancel={() => {}}
    />,
  );
  const sensitive = screen.getByRole("checkbox", { name: "Sensitive" });
  const wayOut = screen.getByRole("checkbox", { name: /Way out \(guessed from the type\)/ });
  expect(sensitive).toHaveProperty("checked", false);
  expect(wayOut).toHaveProperty("checked", true);
  fireEvent.click(sensitive);
  fireEvent.click(wayOut);
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  const correction = onSave.mock.lastCall?.[0];
  expect(correction.marks).toEqual(["sensitive", "open_to_outsiders"]);
  expect(isCorrections({ vm: correction }, guessed)).toBe(true);
  const corrected = applyCorrections(guessed, { vm: correction });
  expect(corrected.nodes[0]?.marks).toEqual([
    { name: "sensitive", evidence: { source: "Corrected by you in Archmorph.", status: "stated" } },
    { name: "open_to_outsiders", evidence: { source: "main.tf:3", status: "observed" } },
  ]);
  expect(isGraph(corrected)).toBe(true);
  // Removing every mark leaves the field out, as the server does.
  const none = applyCorrections(guessed, { vm: { ...correction, marks: [] } });
  expect(JSON.parse(JSON.stringify(none)).nodes[0]).not.toHaveProperty("marks");
});

test("saved rights must be known names, each once", () => {
  const evidence = { source: "iam.tf:3", status: "observed" };
  const linked = (rights: unknown) => ({
    nodes: [reading.nodes[0], { ...(reading.nodes[0] as GraphNode), id: "other" }],
    connections: [
      { id: "l", source: (reading.nodes[0] as GraphNode).id, target: "other", evidence, rights },
    ],
  });
  expect(isGraph(linked(undefined))).toBe(true);
  expect(isGraph(linked([{ name: "read", evidence }]))).toBe(true);
  expect(isGraph(linked([]))).toBe(false);
  expect(isGraph(linked([{ name: "admin", evidence }]))).toBe(false);
  expect(
    isGraph(
      linked([
        { name: "read", evidence },
        { name: "read", evidence },
      ]),
    ),
  ).toBe(false);
});

test("a link keeps its rights only while its ends stay the same", () => {
  const evidence = { source: "iam.tf:3", status: "observed" } as const;
  const [a, b] = ["a", "b"];
  const graph: GraphData = {
    nodes: [
      { ...(reading.nodes[0] as GraphNode), id: a },
      { ...(reading.nodes[0] as GraphNode), id: b },
    ],
    connections: [
      {
        id: "l",
        source: a,
        target: b,
        kind: "needs",
        rights: [{ name: "read", evidence }],
        evidence,
      },
    ],
  };
  const kept = applyCorrections(graph, {}, { l: { source: a, target: b, kind: "sends_to" } });
  expect(kept.connections[0]?.rights).toEqual([{ name: "read", evidence }]);
  const turned = applyCorrections(graph, {}, { l: { source: b, target: a, kind: "needs" } });
  expect(turned.connections[0]).not.toHaveProperty("rights");
  const same = { name: "B", kind: "azurerm_windows_virtual_machine", provider: "azure" } as const;
  const renamed = applyCorrections(graph, { b: same });
  expect(renamed.connections[0]?.rights).toEqual([{ name: "read", evidence }]);
  const retyped = applyCorrections(graph, { b: { ...same, kind: "custom_thing" } });
  expect(retyped.connections[0]).not.toHaveProperty("rights");
  const moved = applyCorrections(graph, { b: { ...same, provider: "gcp" } });
  expect(moved.connections[0]).not.toHaveProperty("rights");
});

test("saved marks must be known names, each once", () => {
  const ok = { name: "jobs", kind: "unknown", provider: "azure" };
  expect(isCorrections({ vm: { ...ok, marks: [] } }, reading)).toBe(true);
  expect(isCorrections({ vm: { ...ok, marks: ["secret"] } }, reading)).toBe(false);
  expect(isCorrections({ vm: { ...ok, marks: ["way_out", "way_out"] } }, reading)).toBe(false);
  expect(isCorrections({ vm: { ...ok, marks: "way_out" } }, reading)).toBe(false);
  const marked = (marks: unknown) => ({
    nodes: [{ ...(reading.nodes[0] as GraphNode), marks }],
    connections: [],
  });
  const evidence = { source: "Guessed from the type.", status: "inferred" };
  expect(isGraph(reading)).toBe(true);
  expect(isGraph(marked([{ name: "sensitive", evidence }]))).toBe(true);
  expect(isGraph(marked([{ name: "public", evidence }]))).toBe(false);
  expect(isGraph(marked([{ name: "sensitive" }]))).toBe(false);
  expect(isGraph(marked([{ name: "sensitive", evidence, extra: 1 }]))).toBe(false);
  expect(
    isGraph(
      marked([
        { name: "sensitive", evidence },
        { name: "sensitive", evidence },
      ]),
    ),
  ).toBe(false);
});
