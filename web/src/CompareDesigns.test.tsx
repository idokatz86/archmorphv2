import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { CompareDesigns } from "./CompareDesigns";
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
