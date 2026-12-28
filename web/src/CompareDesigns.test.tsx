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
