import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import type { Catalog, GraphData } from "./GraphView";
import { type Answer, StressStep } from "./StressStep";

afterEach(cleanup);

const read = { source: "input", status: "observed" } as const;
const graph: GraphData = {
  nodes: [
    {
      id: "shop",
      name: "shop",
      kind: "aws_ecs_service",
      provider: "aws",
      region: "a",
      evidence: read,
    },
    {
      id: "orders",
      name: "orders",
      kind: "custom_thing",
      provider: "aws",
      region: "a",
      evidence: read,
    },
  ],
  connections: [{ id: "c1", source: "shop", target: "orders", evidence: read }],
};
const catalog: Catalog = new Map([
  [
    "aws_ecs_service",
    {
      capability: "runs",
      serviceName: "Amazon ECS",
      productIcon: "/icons/aws/serverless_container.svg",
    },
  ],
]);
const answer: Answer = {
  kind: "failure",
  failure: { type: "node", value: "orders" },
  data: {
    affected: [
      { node_id: "orders", status: "failed", path: ["orders"] },
      { node_id: "shop", status: "failed", path: ["shop", "orders"] },
    ],
    unknown: [],
    total: 2,
    affected_count: 2,
    unaffected_count: 0,
  },
};
const noop = () => {};
const props = {
  graph,
  catalog,
  question: "failure" as const,
  onChoose: noop,
  onBack: noop,
  multiplier: "2",
  onMultiplier: noop,
  onPick: noop,
  onReceiver: noop,
  onTryAnother: noop,
  onClear: noop,
  focus: null,
  onFocusLine: noop,
  stress: answer,
  request: { loading: false, message: "" },
};

test("focus moves to the heading of each new stage, not on first show", () => {
  const { rerender } = render(<StressStep {...props} stage="choose" />);
  expect(document.activeElement).toBe(document.body);
  rerender(<StressStep {...props} stage="pick" />);
  expect(document.activeElement?.textContent).toBe("What stops if something fails?");
  rerender(<StressStep {...props} stage="result" />);
  expect(document.activeElement?.id).toBe("stress-title");
  rerender(<StressStep {...props} stage="choose" />);
  expect(document.activeElement?.textContent).toBe("What do you want to know?");
});

test("answer lines show the product's own icon beside its name, others the neutral icon", () => {
  const { container } = render(<StressStep {...props} stage="result" />);
  const icon = container.querySelector('img.part-icon[src="/icons/aws/serverless_container.svg"]');
  expect(icon?.getAttribute("alt")).toBe("");
  expect(icon?.nextElementSibling?.textContent).toBe("Amazon ECS");
  expect(container.querySelectorAll("img.part-icon")).toHaveLength(1);
  expect(container.querySelector("svg.part-icon")?.nextElementSibling?.textContent).toBe(
    "custom_thing",
  );
  expect(screen.getAllByRole("button", { pressed: false }).length).toBeGreaterThan(0);
});
