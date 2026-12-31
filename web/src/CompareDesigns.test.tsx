import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { CompareDesigns, DesignChanges, useComparison } from "./CompareDesigns";
import type { GraphData } from "./GraphView";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const graph: GraphData = {
  nodes: [
    {
      id: "a",
      name: "Service",
      kind: "old",
      provider: "aws",
      region: null,
      evidence: { source: "input", status: "observed" },
    },
  ],
  connections: [],
};
const result = {
  nodes: {
    added: [],
    removed: [],
    changed: [{ id: "a", fields: { kind: { before: "old", after: "new" } } }],
  },
  connections: { added: [], removed: [], changed: [] },
  evidence_changes: [],
};
const response = (data: unknown, ok = true) => ({
  ok,
  headers: new Headers({ "X-Request-ID": "req-123" }),
  json: async () => data,
});

test("compares when opened, displays values, and selects the new version", async () => {
  const fetchMock = vi.fn().mockResolvedValue(response(result));
  const select = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  render(<CompareDesigns original={graph} variant={graph} onSelect={select} />);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("button", { name: "What changed" })).toBeNull();
  expect(await screen.findByText(/kind: "old" → "new"/)).toBeTruthy();
  expect(screen.getByText("The new version changes 1 part.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /^Service/ }));
  expect(select).toHaveBeenCalledWith("a", "variant");
});

test("displays server errors and request IDs and can retry", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(response({ detail: "Bad graph" }, false))
      .mockResolvedValueOnce(response(result)),
  );
  render(<CompareDesigns original={graph} variant={graph} onSelect={() => {}} />);
  expect((await screen.findByRole("alert")).textContent).toContain("Bad graph");
  fireEvent.click(screen.getByText("Details", { selector: "summary" }));
  expect(screen.getByText("Request ID: req-123")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Try comparison again" }));
  expect(await screen.findByText(/kind: "old" → "new"/)).toBeTruthy();
});

test("ignores an older response after closing and reopening", async () => {
  const pending: ((value: unknown) => void)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise((resolve) => pending.push(resolve))),
  );
  const { rerender } = render(
    <CompareDesigns key="first" original={graph} variant={graph} onSelect={() => {}} />,
  );
  rerender(<CompareDesigns key="second" original={graph} variant={graph} onSelect={() => {}} />);
  await act(async () => pending[1]?.(response(result)));
  await waitFor(() => expect(screen.getByText(/kind: "old" → "new"/)).toBeTruthy());
  await act(async () => pending[0]?.(response({ detail: "Old error" }, false)));
  expect(screen.queryByText(/Old error/)).toBeNull();
});

test("names a connection whose evidence changed, counts it and shows product icons", async () => {
  const two: GraphData = {
    nodes: [
      { ...graph.nodes[0], id: "web", name: "Web shop", kind: "aws_ecs_service" },
      { ...graph.nodes[0], id: "db", name: "Orders", kind: "custom_thing" },
    ] as GraphData["nodes"],
    connections: [
      {
        id: "c1",
        source: "web",
        target: "db",
        evidence: { source: "input", status: "observed" },
      },
    ],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      response({
        nodes: { added: [], removed: [], changed: [{ id: "web", fields: {} }] },
        connections: { added: [], removed: [], changed: [] },
        evidence_changes: [
          {
            item_type: "connection",
            id: "c1",
            before: { source: "input", status: "observed" },
            after: { source: "model", status: "inferred" },
          },
        ],
      }),
    ),
  );
  const catalog = new Map([
    [
      "aws_ecs_service",
      {
        capability: "runs" as const,
        serviceName: "Amazon ECS",
        productIcon: "/icons/aws/serverless_container.svg",
      },
    ],
  ]);
  const { container } = render(
    <CompareDesigns original={two} variant={two} catalog={catalog} onSelect={() => {}} />,
  );
  const connections = await screen.findByRole("region", { name: "Connections" });
  expect(connections.querySelector("li")?.textContent).toMatch(
    /^Changed: Web shop needs OrdersNow inferred, not read/,
  );
  const icon = container.querySelector('img.part-icon[src="/icons/aws/serverless_container.svg"]');
  expect(icon?.getAttribute("alt")).toBe("");
  expect(icon?.nextElementSibling?.textContent).toBe("Amazon ECS");
});

const queues = new Map([
  [
    "aws_sqs_queue",
    {
      capability: "messages" as const,
      serviceName: "Amazon SQS",
      productIcon: "/icons/aws/queue.svg",
    },
  ],
  [
    "azure_servicebus_queue",
    {
      capability: "messages" as const,
      serviceName: "Azure Service Bus queues",
      productIcon: "/icons/azure/queue.svg",
    },
  ],
]);
const queue = (kind: string, provider: "aws" | "azure", region: string | null): GraphData => ({
  nodes: [
    { ...graph.nodes[0], id: "q", name: "Orders queue", kind, provider, region },
  ] as GraphData["nodes"],
  connections: [],
});

test("a part that moves to another service shows both services with their icons", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      response({
        ...result,
        nodes: {
          added: [],
          removed: [],
          changed: [
            {
              id: "q",
              fields: {
                kind: { before: "aws_sqs_queue", after: "azure_servicebus_queue" },
                provider: { before: "aws", after: "azure" },
              },
            },
          ],
        },
      }),
    ),
  );
  render(
    <CompareDesigns
      original={queue("aws_sqs_queue", "aws", null)}
      variant={queue("azure_servicebus_queue", "azure", null)}
      catalog={queues}
      onSelect={() => {}}
    />,
  );
  const part = await screen.findByRole("button", { name: /^Orders queue/ });
  expect(part.textContent).toContain("Amazon SQS → Azure Service Bus queues");
  expect(part.querySelectorAll(".part-icon")).toHaveLength(2);
  expect(screen.queryByText(/Uses a different service/)).toBeNull();
  expect(screen.queryByText(/Moves from/)).toBeNull();
});

test("a part that only changes region keeps its service, icon and location line", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      response({
        ...result,
        nodes: {
          added: [],
          removed: [],
          changed: [{ id: "q", fields: { region: { before: "us-east-1", after: "us-west-2" } } }],
        },
      }),
    ),
  );
  render(
    <CompareDesigns
      original={queue("aws_sqs_queue", "aws", "us-east-1")}
      variant={queue("aws_sqs_queue", "aws", "us-west-2")}
      catalog={queues}
      onSelect={() => {}}
    />,
  );
  const part = await screen.findByRole("button", { name: /^Orders queue/ });
  expect(part.querySelectorAll(".part-icon")).toHaveLength(1);
  expect(part.querySelector(".part-product")?.textContent).toBe("Amazon SQS");
  expect(part.textContent).not.toContain("→");
  expect(part.querySelector(".answer-reason")?.textContent).toMatch(/us-east-1|us-west-2/);
});

test("a part's name, service and changes are one answer item, in that order", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      response({
        ...result,
        nodes: {
          added: [],
          removed: [],
          changed: [{ id: "q", fields: { region: { before: "us-east-1", after: "us-west-2" } } }],
        },
      }),
    ),
  );
  render(
    <CompareDesigns
      original={queue("aws_sqs_queue", "aws", "us-east-1")}
      variant={queue("aws_sqs_queue", "aws", "us-west-2")}
      catalog={queues}
      onSelect={() => {}}
    />,
  );
  const part = await screen.findByRole("button", { name: /^Orders queue/ });
  expect(part.matches("button.answer-item")).toBe(true);
  const name = part.querySelector("b");
  const product = part.querySelector(".part-product");
  const reason = part.querySelector(".answer-reason");
  expect(name?.textContent).toBe("Orders queue");
  expect(part.querySelector("b, .part-product, .answer-reason")).toBe(name);
  if (!name || !product || !reason) throw new Error("A piece of the part is missing");
  expect(name.compareDocumentPosition(product) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(product.compareDocumentPosition(reason) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(part.nextElementSibling?.matches("details")).toBe(true);
});

test("explains changed settings in plain words, an open firewall first with a warning", async () => {
  const two: GraphData = {
    nodes: [
      { ...graph.nodes[0], id: "db", name: "Orders", kind: "aws_db_instance" },
      { ...graph.nodes[0], id: "sg", name: "Web firewall", kind: "aws_security_group" },
    ] as GraphData["nodes"],
    connections: [],
  };
  const setting = (name: string, value: unknown, ports?: string) => ({
    name,
    value,
    ...(ports ? { ports } : {}),
    source: "main.tf",
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      response({
        ...result,
        nodes: {
          added: [],
          removed: [],
          changed: [
            {
              id: "db",
              fields: {},
              settings: [
                {
                  name: "encryption",
                  before: setting("encryption", true),
                  after: setting("encryption", false),
                },
                {
                  name: "backup_retention_days",
                  before: setting("backup_retention_days", 7),
                  after: setting("backup_retention_days", 14),
                },
              ],
            },
            {
              id: "sg",
              fields: {},
              settings: [
                {
                  name: "size",
                  before: setting("size", "t3.micro"),
                  after: setting("size", "t3.large"),
                },
                {
                  name: "inbound_rule",
                  before: null,
                  after: setting("inbound_rule", "0.0.0.0/0", "22"),
                },
              ],
            },
          ],
        },
      }),
    ),
  );
  render(<CompareDesigns original={two} variant={two} onSelect={() => {}} />);
  expect(await screen.findByText("The new version changes 2 parts.")).toBeTruthy();
  const parts = screen.getAllByRole("button", { name: /Orders|Web firewall/ });
  expect(parts[0]?.textContent).toContain("Web firewall");
  const reasons = parts[0]?.querySelectorAll(".answer-reason") ?? [];
  expect(reasons[0]?.textContent).toBe(" Warning: Firewall: now open to the internet on port 22");
  expect(reasons[0]?.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
  expect(reasons[1]?.textContent).toBe("Size: t3.micro → t3.large");
  expect(screen.getByText("Encryption: now off")).toBeTruthy();
  expect(screen.getByText("Backup retention: 7 days → 14 days")).toBeTruthy();
});

test("a new part that is open to the internet comes first, with a warning", async () => {
  const part = (id: string, value?: string) => ({
    ...graph.nodes[0],
    id,
    name: id,
    ...(value && {
      settings: [{ name: "inbound_rule", value, ports: "22", source: "main.tf:1" }],
    }),
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      response({
        ...result,
        nodes: {
          added: [part("queue"), part("office", "10.0.0.0/8"), part("door", "0.0.0.0/0")],
          removed: [],
          changed: [],
        },
      }),
    ),
  );
  render(<CompareDesigns original={graph} variant={graph} onSelect={() => {}} />);
  const added = await screen.findByRole("region", { name: "Added" });
  const names = [...added.querySelectorAll("button")].map((button) => button.textContent);
  expect(names[0]).toContain("Door");
  expect(names[0]).toContain("Firewall: now open to the internet on port 22");
  expect(names.join()).not.toContain("10.0.0.0/8");
});

test("a changed part newly open to the internet comes before added and removed parts", async () => {
  const part = (id: string) => ({ ...graph.nodes[0], id, name: id });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      response({
        ...result,
        nodes: {
          added: [part("queue")],
          removed: [part("cache")],
          changed: [
            {
              id: "a",
              fields: {},
              settings: [
                {
                  name: "inbound_rule",
                  before: null,
                  after: {
                    name: "inbound_rule",
                    value: "0.0.0.0/0",
                    ports: "22",
                    source: "main.tf",
                  },
                },
              ],
            },
          ],
        },
      }),
    ),
  );
  render(<CompareDesigns original={graph} variant={graph} onSelect={() => {}} />);
  await screen.findByRole("region", { name: "Changed" });
  const sections = [...document.querySelectorAll(".comparison-results section")].map((section) =>
    section.getAttribute("aria-label"),
  );
  expect(sections).toEqual(["Changed", "Added", "Removed"]);
});

test("newer files are named as the ones that make the change", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      response({
        ...result,
        nodes: {
          added: [graph.nodes[0], { ...graph.nodes[0], id: "b" }],
          removed: [],
          changed: [],
        },
      }),
    ),
  );
  const select = vi.fn();
  render(<CompareDesigns original={graph} variant={graph} newerFiles onSelect={select} />);
  expect(await screen.findByText("The newer files add 2 parts.")).toBeTruthy();
  expect(screen.queryByText(/The new version/)).toBeNull();
});

test("the sentence about a change counts added, removed and changed parts", async () => {
  const { changeSentence } = await import("./CompareDesigns");
  expect(changeSentence(3, 1, 2)).toBe("3 parts added, 1 removed, 2 changed.");
  expect(changeSentence(0, 1, 0)).toBe("1 part removed.");
  expect(changeSentence(0, 0, 0)).toBe("Nothing changed.");
});

function Changes({ before, after }: { before: GraphData; after: GraphData }) {
  const comparison = useComparison(before, after);
  return <DesignChanges before={before} after={after} comparison={comparison} onOpen={() => {}} />;
}

test("a change that only gives a connection another source is not called nothing", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      response({
        ...result,
        nodes: { added: [], removed: [], changed: [] },
        evidence_changes: [
          {
            item_type: "connection",
            id: "c",
            before: { source: "input", status: "observed" },
            after: { source: "you", status: "stated" },
          },
        ],
      }),
    ),
  );
  render(<Changes before={graph} after={{ ...graph }} />);
  expect(await screen.findByText("No parts changed, only how they connect.")).toBeTruthy();
  expect(screen.queryByText("Nothing changed.")).toBeNull();
});

test("a removed part opens its details, though it is no longer in the design", async () => {
  const removed = graph.nodes[0];
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        response({ ...result, nodes: { added: [], removed: [removed], changed: [] } }),
      ),
  );
  render(<Changes before={graph} after={{ nodes: [], connections: [] }} />);
  expect(await screen.findByText("1 part removed.")).toBeTruthy();
  const name = screen.getByText("Service");
  const details = name.closest("details");
  expect(name.tagName).toBe("SUMMARY");
  expect(details?.open).toBe(false);
  fireEvent.click(name);
  expect(details?.open).toBe(true);
  expect(screen.getByText("Read from your input.")).toBeTruthy();
});
