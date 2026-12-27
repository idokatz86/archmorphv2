import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { GraphView } from "./GraphView";

test("explains when a graph has no components", () => {
  render(<GraphView graph={{ nodes: [], connections: [] }} />);

  expect(screen.getByText(/This graph is empty/)).toBeTruthy();
});

test("explains when graph data does not match the graph format", () => {
  render(<GraphView graph={{ nodes: [{ id: "orphan" }], connections: [] }} />);

  expect(screen.getByRole("alert").textContent).toContain("This graph is invalid");
});
