import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { type Edge, getNodesBounds, getViewportForBounds, type Node } from "@xyflow/react";
import dagre from "dagre";
import { type ComponentProps, createElement } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { type GraphData, GraphView, isGraph } from "./GraphView";

const canvas = vi.hoisted(() => ({
  nodes: [] as Node[],
  edges: [] as Edge[],
  minZoom: 0,
  maxZoom: 0,
  fitView: false,
  fitViewOptions: {} as { minZoom?: number; maxZoom?: number; padding?: unknown },
  fitViewAction: vi.fn(),
  startZoom: undefined as number | undefined,
}));
vi.mock("@xyflow/react", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@xyflow/react")>();
  return {
    ...actual,
    useReactFlow: () => ({ fitView: canvas.fitViewAction }),
    ReactFlow: (props: ComponentProps<typeof actual.ReactFlow>) => {
      canvas.nodes = props.nodes ?? [];
      canvas.edges = props.edges ?? [];
      canvas.minZoom = props.minZoom ?? 0.5;
      canvas.maxZoom = props.maxZoom ?? 0;
      canvas.fitView = props.fitView ?? false;
      canvas.fitViewOptions = props.fitViewOptions ?? {};
      return createElement(
        actual.ReactFlow,
        canvas.startZoom === undefined
          ? props
          : { ...props, fitView: false, defaultViewport: { x: 0, y: 0, zoom: canvas.startZoom } },
      );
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
              aws: {
                name: "Amazon ECS on AWS Fargate",
                terraform_type: "aws_ecs_service",
                other_types: [],
              },
            },
          },
          {
            name: "postgresql_database",
            services: {
              aws: {
                name: "Amazon RDS for PostgreSQL",
                terraform_type: "aws_db_instance",
                other_types: [],
              },
            },
          },
          {
            name: "container_registry",
            services: {
              aws: {
                name: "Amazon ECR",
                terraform_type: "aws_ecr_repository",
                other_types: [],
              },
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

  expect(screen.getByText(/This design has no parts yet/)).toBeTruthy();
});

test("shows readable part names while retaining the exact name in details", () => {
  const graph: GraphData = {
    nodes: [
      {
        id: "queue",
        name: "paid_orders",
        kind: "aws_sqs_queue",
        provider: "aws",
        region: null,
        evidence: { source: "main.tf", status: "observed" },
      },
    ],
    connections: [],
  };
  const { container } = render(<GraphView graph={graph} initialSelectedId="queue" />);
  expect(container.querySelector(".graph-node-name")?.textContent).toBe("Paid orders");
  expect(container.querySelector(".node-details h3")?.textContent).toBe("Paid orders");
  expect(container.querySelector(".node-details details")?.textContent).toContain("paid_orders");
  expect(
    container.querySelector('.react-flow__node[data-id="queue"]')?.getAttribute("aria-label"),
  ).toMatch(/^Paid orders, /);
});

test("places dependents and dependencies in two columns on narrow screens", () => {
  const previous = window.matchMedia;
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  const edge = (source: string, target: string) => ({
    id: `${source}-${target}`,
    source,
    target,
    evidence: { source: "input", status: "observed" as const },
  });
  const graph: GraphData = {
    nodes: ["front", "shop", "orders", "worker", "audit"].map((id) => ({
      id,
      name: id,
      kind: "service",
      provider: "aws",
      region: null,
      evidence: { source: "input", status: "observed" },
    })),
    connections: [
      edge("shop", "front"),
      edge("shop", "orders"),
      edge("orders", "worker"),
      edge("shop", "worker"),
      edge("worker", "audit"),
    ],
  };
  const { unmount } = render(<GraphView graph={graph} />);
  const x = Object.fromEntries(canvas.nodes.map((node) => [node.id, node.position.x]));
  expect(x).toEqual({ shop: 0, front: 232, orders: 232, worker: 0, audit: 232 });
  const top = (id: string) => canvas.nodes.find((node) => node.id === id)?.position.y ?? 0;
  expect(top("worker")).toBeGreaterThanOrEqual(Math.max(top("front"), top("orders")) + 80);
  const route = Object.fromEntries(
    canvas.edges.map((item) => [item.id, [item.sourceHandle, item.targetHandle, item.type]]),
  );
  expect(route).toEqual({
    "shop-front": ["right-source", "left-target", "default"],
    "shop-orders": ["right-source", "left-target", "default"],
    "orders-worker": ["left-source", "right-target", "default"],
    "shop-worker": ["left-source", "left-target", "smoothstep"],
    "worker-audit": ["right-source", "left-target", "default"],
  });
  unmount();
  vi.stubGlobal("matchMedia", previous);
});

test("explains when graph data does not match the graph format", () => {
  render(<GraphView graph={{ nodes: [{ id: "orphan" }], connections: [] }} />);

  expect(screen.getByRole("alert").textContent).toContain("This design cannot be shown");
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

test("tags affected parts in words and explains why in the part panel", () => {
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
      annotations={{
        second: {
          tag: "weakened",
          reason: "Needs Service",
          notes: ["Based on something that was inferred, not read. Check it."],
        },
      }}
      paths={[{ path: ["first", "second"], tone: "warn" }]}
    />,
  );
  expect(container.querySelector(".part-tag.tag-warn")?.textContent).toBe("Weakened");
  expect(container.querySelector(".impact-warn")).toBeTruthy();
  fireEvent.click(screen.getAllByRole("button", { name: /^Service/ })[1] as HTMLElement);
  expect(screen.getByText(": Needs Service.")).toBeTruthy();
  expect(
    screen.getByText("Based on something that was inferred, not read. Check it."),
  ).toBeTruthy();
  unmount();
});

test("a path chosen in an answer stays on the canvas while a search hides other parts", () => {
  const part = (id: string, name: string) => ({
    id,
    name,
    kind: "service",
    provider: "aws",
    region: null,
    evidence: { source: "main.tf", status: "observed" },
  });
  const graph = {
    nodes: [part("front", "Front"), part("shop", "Shop"), part("mail", "Mail")],
    connections: [],
  };
  const { rerender } = render(<GraphView graph={graph} />);
  fireEvent.change(screen.getByLabelText("Search by name or kind"), {
    target: { value: "mail" },
  });
  expect(screen.getByText("1 of 3 components")).toBeTruthy();
  rerender(<GraphView graph={graph} focusPath={{ path: ["front", "shop"], tone: "bad" }} />);
  expect(screen.getByText("3 of 3 components")).toBeTruthy();
});

test("an open part stays shown when a correction renames it away from the search", () => {
  const part = (id: string, name: string) => ({
    id,
    name,
    kind: "service",
    provider: "aws",
    region: null,
    evidence: { source: "main.tf", status: "observed" },
  });
  const graph = { nodes: [part("shop", "Shop"), part("mail", "Mail")], connections: [] };
  const { rerender, container } = render(<GraphView graph={graph} panelMode="search" />);
  fireEvent.change(screen.getByLabelText("Search by name or kind"), {
    target: { value: "shop" },
  });
  fireEvent.click(container.querySelector('.react-flow__node[data-id="shop"]') as HTMLElement);
  rerender(<GraphView graph={graph} panelMode="details" />);
  expect(screen.getByRole("heading", { level: 3, name: "Shop" })).toBeTruthy();
  const renamed = { ...graph, nodes: [part("shop", "Storefront"), part("mail", "Mail")] };
  rerender(<GraphView graph={renamed} panelMode="details" />);
  expect(screen.getByRole("heading", { level: 3, name: "Storefront" })).toBeTruthy();
  rerender(<GraphView graph={renamed} panelMode="search" />);
  expect(container.querySelector('.react-flow__node[data-id="shop"]')).toBeNull();
});

test("the whole system is shown for its picture, and the search is kept for later", () => {
  const part = (id: string, name: string) => ({
    id,
    name,
    kind: "service",
    provider: "aws",
    region: null,
    evidence: { source: "main.tf", status: "observed" },
  });
  const graph = { nodes: [part("shop", "Shop"), part("mail", "Mail")], connections: [] };
  const { rerender, container } = render(<GraphView graph={graph} panelMode="search" />);
  fireEvent.change(screen.getByLabelText("Search by name or kind"), {
    target: { value: "shop" },
  });
  expect(container.querySelector('.react-flow__node[data-id="mail"]')).toBeNull();
  rerender(<GraphView graph={graph} panelMode="none" whole />);
  expect(container.querySelector('.react-flow__node[data-id="mail"]')).toBeTruthy();
  rerender(<GraphView graph={graph} panelMode="search" />);
  expect(container.querySelector('.react-flow__node[data-id="mail"]')).toBeNull();
  expect(screen.getByLabelText("Search by name or kind")).toHaveProperty("value", "shop");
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
  rerender(<GraphView graph={graph} annotations={{ service: { tag: "stops" } }} />);
  expect(layout).toHaveBeenCalledTimes(count);
  expect(container.querySelector(".impact-bad")?.textContent).toContain("Stops");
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
  expect(screen.getByText("View the same system as a list")).toBeTruthy();
  const bounds = getNodesBounds(canvas.nodes);
  const viewport = getViewportForBounds(bounds, 250, 420, 0.00001, 1, 0.2);
  expect(bounds.width * viewport.zoom).toBeLessThanOrEqual(250);
  expect(bounds.height * viewport.zoom).toBeLessThanOrEqual(420);
  const layoutCount = layout.mock.calls.length;
  fireEvent.click(screen.getByText("View the same system as a list"));
  fireEvent.click(screen.getByRole("button", { name: /^Service 199/ }));
  expect(screen.getByRole("heading", { name: "Service 199" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close part details" }));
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
      {
        id: "registry",
        name: "Container images",
        kind: "aws_ecr_repository",
        provider: "aws",
        region: "us-east-1",
        evidence: { source: "main.tf", status: "observed" },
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
  expect(canvas.minZoom).toBe(0.00001);
  expect(canvas.maxZoom).toBe(1);
  expect(canvas.fitView).toBe(true);
  const padding = { top: 88, right: 24, bottom: 96, left: 24 };
  expect(canvas.fitViewOptions).toMatchObject({ minZoom: 0.7, maxZoom: 1, padding });
  fireEvent.click(screen.getByRole("button", { name: "Zoom to fit" }));
  expect(canvas.fitViewAction).toHaveBeenLastCalledWith({
    padding,
    minZoom: 0.00001,
    maxZoom: 1,
  });
  expect(canvas.nodes[0]?.height).toBe(80);
  expect(container.querySelector(".graph-node-kind")?.textContent).toBe(
    "Amazon ECS on AWS Fargate",
  );
  expect(container.querySelector('[data-id="registry"] .capability-other')).toBeTruthy();
  expect(container.querySelector('[data-id="registry"] .graph-node-kind')?.textContent).toBe(
    "Amazon ECR",
  );
  expect(container.querySelectorAll(".graph-node-meta")).toHaveLength(0);
  expect(canvas.edges[0]?.markerEnd).toBeTruthy();
  expect(canvas.edges[0]?.label).toBeUndefined();
  expect(canvas.edges[0]?.style?.strokeDasharray).toBeUndefined();
  expect(canvas.edges[1]?.label).toBeUndefined();
  expect(canvas.edges[1]?.style?.strokeDasharray).toBe("5 4");
  expect(canvas.edges[0]?.style?.stroke).toBe("var(--color-connection)");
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
  expect(screen.getByRole("complementary", { name: "Application" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close part details" }));
  expect(onNodeSelect).toHaveBeenLastCalledWith(null);
  expect(onPanelClose).toHaveBeenCalledOnce();

  rerender(<GraphView graph={graph} panelMode="list" />);
  expect(screen.getByRole("complementary", { name: "Components and connections" })).toBeTruthy();
  expect(screen.getByRole("list", { name: "Components" })).toBeTruthy();
  expect(screen.queryByLabelText("Search by name or kind")).toBeNull();
  rerender(<GraphView graph={graph} panelMode="search" />);
  expect(screen.getByRole("complementary", { name: "Search components" })).toBeTruthy();
  expect(screen.getByLabelText("Search by name or kind")).toBeTruthy();
  expect(screen.queryByRole("list", { name: "Components" })).toBeNull();
  rerender(<GraphView graph={graph} panelMode="details" />);
  expect(screen.queryByLabelText("Search by name or kind")).toBeNull();
  expect(screen.queryByRole("list", { name: "Components" })).toBeNull();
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
  expect(container.querySelector(".graph-node-kind")?.textContent).toBe("aws_ecs_service");
});

test("arrow keys move the focus to the nearest part in that direction and Enter opens it", () => {
  const part = (id: string) => ({
    id,
    name: id,
    kind: "service",
    provider: "aws" as const,
    region: null,
    evidence: { source: "input", status: "observed" as const },
  });
  const edge = (source: string, target: string) => ({
    id: `${source}-${target}`,
    source,
    target,
    evidence: { source: "input", status: "observed" as const },
  });
  const graph: GraphData = {
    nodes: ["front", "upper", "lower", "end"].map(part),
    connections: [
      edge("front", "upper"),
      edge("front", "lower"),
      edge("upper", "end"),
      edge("lower", "end"),
    ],
  };
  const { container } = render(<GraphView graph={graph} panelMode="details" />);
  const element = (id: string) =>
    container.querySelector(`.react-flow__node[data-id="${id}"]`) as HTMLElement;
  const position = (id: string) => canvas.nodes.find((node) => node.id === id)?.position;
  const [top, bottom] = ["upper", "lower"].sort(
    (a, b) => (position(a)?.y ?? 0) - (position(b)?.y ?? 0),
  ) as [string, string];

  element("front").focus();
  fireEvent.keyDown(element("front"), { key: "ArrowLeft" });
  expect(document.activeElement).toBe(element("front"));
  fireEvent.keyDown(element("front"), { key: "ArrowRight" });
  expect([element("upper"), element("lower")]).toContain(document.activeElement);
  (document.activeElement as HTMLElement).blur();
  element(top).focus();
  fireEvent.keyDown(element(top), { key: "ArrowDown" });
  expect(document.activeElement).toBe(element(bottom));
  fireEvent.keyDown(element(bottom), { key: "ArrowUp" });
  expect(document.activeElement).toBe(element(top));
  fireEvent.keyDown(element(top), { key: "ArrowRight" });
  expect(document.activeElement).toBe(element("end"));
  expect(element("end").getAttribute("aria-describedby")).toBeTruthy();

  fireEvent.keyDown(element("end"), { key: "Enter" });
  expect(screen.getByRole("heading", { level: 3, name: "End" })).toBeTruthy();
});

test("the list and the part panel show the product's own icon beside its name", async () => {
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
      {
        id: "mystery",
        name: "Mystery",
        kind: "custom_thing",
        provider: "aws",
        region: null,
        evidence: { source: "input", status: "observed" },
      },
    ],
    connections: [],
  };
  const onCatalog = vi.fn();
  const { container, rerender } = render(
    <GraphView graph={graph} panelMode="list" onCatalog={onCatalog} />,
  );
  await waitFor(() => expect(onCatalog).toHaveBeenCalled());
  expect(onCatalog.mock.lastCall?.[0].get("aws_ecs_service")?.serviceName).toBe(
    "Amazon ECS on AWS Fargate",
  );
  const list = screen.getByRole("list", { name: "Components" });
  const icon = list.querySelector('img.part-icon[src="/icons/aws/serverless_container.svg"]');
  expect(icon?.getAttribute("alt")).toBe("");
  expect(icon?.getAttribute("width")).toBe("24");
  expect(icon?.parentElement?.textContent).toBe("Amazon ECS on AWS Fargate");
  expect(list.querySelectorAll("img.part-icon")).toHaveLength(1);
  expect(list.querySelectorAll("svg.part-icon")).toHaveLength(1);

  fireEvent.click(screen.getByRole("button", { name: "Application" }));
  rerender(<GraphView graph={graph} panelMode="details" onCatalog={onCatalog} />);
  const panel = screen.getByRole("complementary", { name: "Application" });
  expect(
    panel.querySelector('img.part-icon[src="/icons/aws/serverless_container.svg"]'),
  ).toBeTruthy();
  expect(container.querySelector("p.part-product")?.textContent).toContain(
    "Amazon ECS on AWS Fargate",
  );
});

function part(id: string, name: string) {
  return {
    id,
    name,
    kind: "aws_ecs_service",
    provider: "aws" as const,
    region: "us-east-1",
    evidence: { source: "main.tf", status: "observed" as const },
  };
}

test.each([
  [1, ""],
  [0.5, "zoom-far"],
  [0.2, "zoom-very-far"],
])("at zoom %s the canvas fades part details: %s", (zoom, expected) => {
  canvas.startZoom = zoom;
  try {
    const { container } = render(
      <GraphView graph={{ nodes: [part("app", "Application")], connections: [] }} />,
    );
    const wrap = container.querySelector(".graph-canvas-wrap");
    expect(wrap?.classList.contains("zoom-far")).toBe(expected !== "");
    expect(wrap?.classList.contains("zoom-very-far")).toBe(expected === "zoom-very-far");
  } finally {
    canvas.startZoom = undefined;
  }
});

test("a long or Hebrew name keeps its direction and full text", () => {
  const longName = `Payments ${"service ".repeat(20)}`.trim();
  render(
    <GraphView
      graph={{ nodes: [part("he", "שירות תשלומים"), part("long", longName)], connections: [] }}
    />,
  );
  expect(
    document.querySelector('.graph-node-name[title="שירות תשלומים"]')?.getAttribute("dir"),
  ).toBe("auto");
  expect(document.querySelector(`.graph-node-name[title="${longName}"]`)?.textContent).toBe(
    longName,
  );
});

test("a part connected to itself renders its connection", () => {
  render(
    <GraphView
      graph={{
        nodes: [part("worker", "Worker")],
        connections: [
          {
            id: "loop",
            source: "worker",
            target: "worker",
            evidence: { source: "main.tf", status: "observed" },
          },
        ],
      }}
      panelMode="details"
      initialSelectedId="worker"
    />,
  );
  expect(canvas.nodes).toHaveLength(1);
  expect(canvas.edges.map((edge) => [edge.source, edge.target])).toEqual([["worker", "worker"]]);
  expect(screen.getByRole("complementary", { name: "Worker" }).textContent).toContain("Worker");
});

test("accepts a part with settings and refuses unknown setting fields", () => {
  const withSettings = (setting: Record<string, unknown>) => ({
    nodes: [
      {
        id: "sg",
        name: "Firewall",
        kind: "aws_security_group",
        provider: "aws",
        region: null,
        settings: [setting],
        evidence: { source: "main.tf", status: "observed" },
      },
    ],
    connections: [],
  });
  const rule = { name: "inbound_rule", value: "0.0.0.0/0", ports: "22", source: "main.tf" };
  expect(isGraph(withSettings(rule))).toBe(true);
  expect(isGraph(withSettings({ name: "encryption", value: null, source: "main.tf" }))).toBe(true);
  expect(isGraph(withSettings({ ...rule, secret: "x" }))).toBe(false);
  expect(isGraph(withSettings({ ...rule, name: "colour" }))).toBe(false);
  expect(isGraph(withSettings({ ...rule, source: "" }))).toBe(false);
});

test("refuses settings the server would refuse", () => {
  const withSettings = (...settings: Record<string, unknown>[]) => ({
    nodes: [
      {
        id: "sg",
        name: "Firewall",
        kind: "aws_security_group",
        provider: "aws",
        region: null,
        settings,
        evidence: { source: "main.tf", status: "observed" },
      },
    ],
    connections: [],
  });
  const rule = { name: "inbound_rule", value: "0.0.0.0/0", ports: "22", source: "main.tf" };
  const encryption = { name: "encryption", value: true, source: "main.tf" };
  expect(isGraph(withSettings(rule, rule, encryption))).toBe(true);
  expect(isGraph(withSettings({ ...rule, value: true }))).toBe(false);
  expect(isGraph(withSettings({ ...encryption, ports: "22" }))).toBe(false);
  expect(isGraph(withSettings({ ...encryption, value: 1.5 }))).toBe(false);
  expect(isGraph(withSettings(encryption, { ...encryption, value: false }))).toBe(false);
  expect(isGraph(withSettings(...Array.from({ length: 201 }, () => rule)))).toBe(false);
});

test("in areas, lines follow routes and those of a hovered or focused part stand out", async () => {
  const part = (id: string, area: string) => ({
    id,
    name: id,
    kind: "aws_lambda_function",
    provider: "aws",
    region: null,
    area,
    evidence: { source: "wish", status: "proposed" as const },
  });
  const link = (source: string, target: string) => ({
    id: `${source}-${target}`,
    source,
    target,
    kind: "sends_to",
    evidence: { source: "wish", status: "proposed" as const },
  });
  const graph = {
    nodes: [part("web", "Front"), part("api", "Front"), part("db", "Data"), part("files", "Data")],
    connections: [link("web", "api"), link("api", "db"), link("api", "files")],
  } as GraphData;
  const { container } = render(<GraphView graph={graph} />);
  await waitFor(() => expect(canvas.edges).toHaveLength(3));
  expect(canvas.edges.every((edge) => edge.type === "routed")).toBe(true);
  const opacity = (id: string) => canvas.edges.find((edge) => edge.id === id)?.style?.opacity;
  expect(opacity("web-api")).toBe(0.5);

  const db = container.querySelector('.react-flow__node[data-id="db"]') as HTMLElement;
  fireEvent.mouseEnter(db);
  await waitFor(() => expect(opacity("api-db")).toBeUndefined());
  expect(opacity("web-api")).toBe(0.25);
  expect(canvas.edges.at(-1)?.id).toBe("api-db");
  fireEvent.mouseLeave(db);
  await waitFor(() => expect(opacity("web-api")).toBe(0.5));

  const web = container.querySelector('.react-flow__node[data-id="web"]') as HTMLElement;
  fireEvent.focus(web);
  await waitFor(() => expect(opacity("web-api")).toBeUndefined());
  expect(opacity("api-db")).toBe(0.25);
  // The pointer passing over another part does not take the focused part's lines away.
  fireEvent.mouseEnter(db);
  await waitFor(() => expect(opacity("api-db")).toBeUndefined());
  fireEvent.mouseLeave(db);
  await waitFor(() => expect(opacity("web-api")).toBeUndefined());
  expect(opacity("api-db")).toBe(0.25);
  fireEvent.blur(web);
  await waitFor(() => expect(opacity("api-db")).toBe(0.5));
});

test("in areas, the whole system shows every line, also where a part runs", async () => {
  const part = (id: string, area: string) => ({
    id,
    name: id,
    kind: "aws_lambda_function",
    provider: "aws",
    region: null,
    area,
    evidence: { source: "wish", status: "proposed" as const },
  });
  const link = (source: string, target: string, kind: string) => ({
    id: `${source}-${target}`,
    source,
    target,
    kind,
    evidence: { source: "wish", status: "proposed" as const },
  });
  const graph = {
    nodes: [part("web", "Front"), part("api", "Front"), part("db", "Data")],
    connections: [link("web", "api", "sends_to"), link("api", "db", "placed_in")],
  } as GraphData;
  const { rerender } = render(<GraphView graph={graph} />);
  await waitFor(() => expect(canvas.edges.map((edge) => edge.id)).toEqual(["web-api"]));
  rerender(<GraphView graph={graph} whole />);
  await waitFor(() =>
    expect(canvas.edges.map((edge) => edge.id).sort()).toEqual(["api-db", "web-api"]),
  );
});

test("marks show as words with icons on the card, in its name, the list and the panel", () => {
  const graph = {
    nodes: [
      {
        id: "mail",
        name: "Mail",
        kind: "aws_sesv2_email_identity",
        provider: "aws",
        region: null,
        marks: [
          { name: "way_out", evidence: { source: "Guessed from the type.", status: "inferred" } },
          {
            name: "sensitive",
            evidence: { source: "Corrected by you in Archmorph.", status: "stated" },
          },
        ],
        evidence: { source: "main.tf:1", status: "observed" },
      },
      {
        id: "plain",
        name: "Plain",
        kind: "service",
        provider: "aws",
        region: null,
        evidence: { source: "main.tf:2", status: "observed" },
      },
    ],
    connections: [],
  };
  expect(isGraph(graph)).toBe(true);
  const { container } = render(<GraphView graph={graph} />);
  const card = container.querySelector(".graph-node .part-marks");
  // The longest word goes last, so that short ones share a line on a narrow card.
  expect([...(card?.querySelectorAll("li") ?? [])].map((item) => item.textContent)).toEqual([
    "Sensitive",
    "Way out",
  ]);
  expect(card?.querySelectorAll("svg[aria-hidden='true']")).toHaveLength(2);
  expect(card?.querySelector(".evidence-inferred")?.textContent).toBe("Way out");
  expect(container.querySelectorAll(".graph-node .part-marks")).toHaveLength(1);
  expect(canvas.nodes.find((node) => node.id === "mail")?.ariaLabel).toMatch(
    /, way out, sensitive$/,
  );
  expect(screen.getByText(/Way out · Sensitive/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Mail" }));
  expect(
    screen.getByText(/Way out: Inferred, not read. Check it. Guessed from the type./),
  ).toBeTruthy();
});
