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

test("compares only on request, displays values, and selects the new version", async () => {
  const fetchMock = vi.fn().mockResolvedValue(response(result));
  const select = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  render(<CompareDesigns original={graph} variant={graph} onSelect={select} />);
  expect(fetchMock).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "What changed" }));
  expect(await screen.findByText(/kind: "old" → "new"/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Service (a)" }));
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
  fireEvent.click(screen.getByRole("button", { name: "What changed" }));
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
  render(<CompareDesigns original={graph} variant={graph} onSelect={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "What changed" }));
  fireEvent.click(screen.getByRole("button", { name: "Close comparison" }));
  fireEvent.click(screen.getByRole("button", { name: "What changed" }));
  await act(async () => pending[1]?.(response(result)));
  await waitFor(() => expect(screen.getByText(/kind: "old" → "new"/)).toBeTruthy());
  await act(async () => pending[0]?.(response({ detail: "Old error" }, false)));
  expect(screen.queryByText(/Old error/)).toBeNull();
});
