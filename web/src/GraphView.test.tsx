import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { GraphView } from "./GraphView";

vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);

test("explains when a graph has no components", () => {
  render(<GraphView graph={{ nodes: [], connections: [] }} />);

  expect(screen.getByText(/This graph is empty/)).toBeTruthy();
});

test("explains when graph data does not match the graph format", () => {
  render(<GraphView graph={{ nodes: [{ id: "orphan" }], connections: [] }} />);

  expect(screen.getByRole("alert").textContent).toContain("This graph is invalid");
});

test("keeps a 200-component graph available to search and inspect", () => {
  const graph = {
    nodes: Array.from({ length: 200 }, (_, index) => ({
      id: `service-${index}`,
      name: `Service ${index}`,
      kind: index === 199 ? "database" : "application_service",
      provider: "aws",
      region: "us-east-1",
      evidence: { source: "Synthetic scale test", status: "observed" },
    })),
    connections: Array.from({ length: 199 }, (_, index) => ({
      id: `connection-${index}`,
      source: `service-${index}`,
      target: `service-${index + 1}`,
      evidence: { source: "Synthetic scale test", status: "observed" },
    })),
  };
  render(<GraphView graph={graph} />);

  expect(screen.getByText("200 of 200 components")).toBeTruthy();
  expect(screen.getByText("View the same graph as tables")).toBeTruthy();
});
