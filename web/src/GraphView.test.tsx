import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import {
  type Edge,
  getNodesBounds,
  getViewportForBounds,
  type Node,
  type Viewport,
} from "@xyflow/react";
import dagre from "dagre";
import { type ComponentProps, createElement } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { type GraphData, GraphView } from "./GraphView";

const canvas = vi.hoisted(() => ({
  nodes: [] as Node[],
  edges: [] as Edge[],
  minZoom: 0,
  defaultViewport: { x: 0, y: 0, zoom: 1 } as Viewport,
}));
vi.mock("@xyflow/react", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@xyflow/react")>();
  return {
    ...actual,
    ReactFlow: (props: ComponentProps<typeof actual.ReactFlow>) => {
      canvas.nodes = props.nodes ?? [];
      canvas.edges = props.edges ?? [];
      canvas.minZoom = props.minZoom ?? 0.5;
      canvas.defaultViewport = props.defaultViewport ?? { x: 0, y: 0, zoom: 1 };
      return createElement(actual.ReactFlow, props);
    },
  };
});

vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        capabilities: [
          {
            name: "serverless_container",
            services: {
              aws: { terraform_type: "aws_ecs_service", other_types: [] },
            },
          },
        ],
      }),
    }),
  );
});

afterEach(cleanup);

test("explains when a graph has no components", () => {
  render(<GraphView graph={{ nodes: [], connections: [] }} />);

  expect(screen.getByText(/This graph is empty/)).toBeTruthy();
});

test("explains when graph data does not match the graph format", () => {
  render(<GraphView graph={{ nodes: [{ id: "orphan" }], connections: [] }} />);

  expect(screen.getByRole("alert").textContent).toContain("This graph is invalid");
});

test("layouts graph IDs that are special JavaScript property names", () => {
  const graph = {
    nodes: ["__proto__", "constructor"].map((id) => ({
      id,
      name: id,
      kind: "service",
      provider: "aws",
      region: null,
      evidence: { source: "input", status: "observed" },
    })),
    connections: [
      {
        id: "edge",
        source: "__proto__",
        target: "constructor",
        evidence: { source: "input", status: "observed" },
      },
    ],
  };
  const { unmount } = render(<GraphView graph={graph} />);
  expect(canvas.nodes).toHaveLength(2);
  expect(
    canvas.nodes.every(
      (node) => Number.isFinite(node.position.x) && Number.isFinite(node.position.y),
    ),
  ).toBe(true);
  unmount();
});

test("shows degraded and unknown impact and the unambiguous failure path", () => {
  const graph = {
    nodes: [
      {
        id: "first",
        name: "Service",
        kind: "service",
        provider: "aws",
        region: null,
        evidence: { source: "main.tf:1", status: "observed" },
      },
      {
        id: "second",
        name: "Service",
        kind: "service",
        provider: "aws",
        region: null,
        evidence: { source: "main.tf:2", status: "observed" },
      },
    ],
    connections: [],
  };
  const { container, unmount } = render(
    <GraphView
      graph={graph}
      annotations={{ second: { status: "degraded", unknown: true, path: ["first", "second"] } }}
    />,
  );
  expect(container.querySelector(".impact-degraded")?.textContent).toContain("△ Degraded");
  expect(container.querySelector(".impact-degraded")?.textContent).toContain("? Unknown location");
  fireEvent.click(screen.getAllByRole("button", { name: /^Service/ })[1] as HTMLElement);
  expect(screen.getByText("Failure path: Service (first) → Service (second)")).toBeTruthy();
  expect(screen.getByText(/Location unknown:/)).toBeTruthy();
  unmount();
});

test("updates annotations without recomputing graph layout", () => {
  const layout = vi.spyOn(dagre, "layout");
  const graph = {
    nodes: [
      {
        id: "service",
        name: "Service",
        kind: "service",
        provider: "aws",
        region: null,
        evidence: { source: "main.tf:1", status: "observed" },
      },
    ],
    connections: [],
  };
  const { rerender, container, unmount } = render(<GraphView graph={graph} annotations={{}} />);
  const count = layout.mock.calls.length;
  rerender(<GraphView graph={graph} annotations={{ service: { status: "failed" } }} />);
  expect(layout).toHaveBeenCalledTimes(count);
  expect(container.querySelector(".impact-failed")?.textContent).toContain("Failed");
  unmount();
  layout.mockRestore();
});

test("keeps a 200-component graph available to search and inspect", () => {
  const layout = vi.spyOn(dagre, "layout");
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
  const bounds = getNodesBounds(canvas.nodes);
  const viewport = getViewportForBounds(bounds, 250, 420, canvas.minZoom, 2, 0.2);
  expect(bounds.width * viewport.zoom).toBeLessThanOrEqual(250);
  expect(bounds.height * viewport.zoom).toBeLessThanOrEqual(420);
  const layoutCount = layout.mock.calls.length;
  fireEvent.click(screen.getByText("View the same graph as tables"));
  fireEvent.click(screen.getByRole("button", { name: /^Service 199/ }));
  expect(screen.getByRole("heading", { name: "Service 199" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close component details" }));
  expect(layout).toHaveBeenCalledTimes(layoutCount);
  fireEvent.change(screen.getByLabelText("Search by name or kind"), {
    target: { value: "database" },
  });
  expect(layout).toHaveBeenCalledTimes(layoutCount + 1);
  layout.mockRestore();
});

test("uses catalog capabilities, 70 percent initial zoom, and directional unlabeled edges", async () => {
  const graph = {
    nodes: [
      {
        id: "app",
        name: "Application",
        kind: "aws_ecs_service",
        provider: "aws",
        region: "us-east-1",
        evidence: { source: "main.tf", status: "observed" },
      },
      {
        id: "db",
        name: "Database",
        kind: "aws_db_instance",
        provider: "aws",
        region: "us-east-1",
        evidence: { source: "model", status: "inferred" },
      },
    ],
    connections: [
      {
        id: "observed",
        source: "app",
        target: "db",
        evidence: { source: "main.tf", status: "observed" },
      },
      {
        id: "inferred",
        source: "db",
        target: "app",
        evidence: { source: "model", status: "inferred" },
      },
    ],
  };
  const { container } = render(<GraphView graph={graph} />);

  await waitFor(() => expect(container.querySelector(".capability-runs")).toBeTruthy());
  expect(canvas.minZoom).toBeLessThan(0.7);
  expect(canvas.defaultViewport.zoom).toBe(0.7);
  expect(canvas.edges[0]?.markerEnd).toBeTruthy();
  expect(canvas.edges[0]?.label).toBeUndefined();
  expect(canvas.edges[0]?.style?.strokeDasharray).toBeUndefined();
  expect(canvas.edges[1]?.label).toBeUndefined();
  expect(canvas.edges[1]?.style?.strokeDasharray).toBe("5 4");
});

test("provides controlled panel modes and reports node selection and panel close", () => {
  const graph: GraphData = {
    nodes: [
      {
        id: "app",
        name: "Application",
        kind: "aws_ecs_service",
        provider: "aws",
        region: null,
        evidence: { source: "input", status: "observed" },
      },
    ],
    connections: [],
  };
  const onNodeSelect = vi.fn();
  const onPanelClose = vi.fn();
  const { rerender } = render(
    <GraphView
      graph={graph}
      panelMode="list"
      onNodeSelect={onNodeSelect}
      onPanelClose={onPanelClose}
    />,
  );

  fireEvent.click(screen.getByRole("button", { name: "Application" }));
  expect(onNodeSelect).toHaveBeenLastCalledWith(graph.nodes[0]);
  rerender(
    <GraphView
      graph={graph}
      panelMode="details"
      onNodeSelect={onNodeSelect}
      onPanelClose={onPanelClose}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Close component details" }));
  expect(onNodeSelect).toHaveBeenLastCalledWith(null);
  expect(onPanelClose).toHaveBeenCalledOnce();

  rerender(<GraphView graph={graph} panelMode="list" />);
  expect(screen.getByRole("table", { name: "Components" })).toBeTruthy();
  expect(screen.queryByLabelText("Search by name or kind")).toBeNull();
  rerender(<GraphView graph={graph} panelMode="search" />);
  expect(screen.getByLabelText("Search by name or kind")).toBeTruthy();
  expect(screen.queryByRole("table", { name: "Components" })).toBeNull();
  rerender(<GraphView graph={graph} panelMode="none" />);
  expect(screen.queryByLabelText("Search by name or kind")).toBeNull();
  expect(screen.queryByRole("table", { name: "Components" })).toBeNull();
});

test("falls back to Other and communicates when the catalog is unavailable", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("network unavailable")));
  const graph = {
    nodes: [
      {
        id: "app",
        name: "Application",
        kind: "aws_ecs_service",
        provider: "aws",
        region: null,
        evidence: { source: "input", status: "observed" },
      },
    ],
    connections: [],
  };
  const { container } = render(<GraphView graph={graph} />);

  expect(await screen.findByText(/Service categories are unavailable/)).toBeTruthy();
  expect(container.querySelector(".capability-other")).toBeTruthy();
});
