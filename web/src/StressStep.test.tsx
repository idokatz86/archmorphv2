import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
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
  onPromises: () => {},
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
    "Unknown type",
  );
  expect(container.textContent).not.toContain("custom_thing");
  expect(screen.getAllByRole("button", { pressed: false }).length).toBeGreaterThan(0);
});

test("a part that cannot be reached says so with its own icon", () => {
  const unreachable: Answer = {
    ...answer,
    data: {
      ...answer.data,
      affected: [
        { node_id: "orders", status: "failed", path: ["orders"] },
        { node_id: "shop", status: "unreachable", path: ["orders", "shop"] },
      ],
    },
  } as Answer;
  const { container } = render(<StressStep {...props} stage="result" stress={unreachable} />);
  const group = screen.getByRole("region", { name: "Cannot be reached" });
  expect(group.querySelector("h4")?.textContent).toBe("Cannot be reached");
  expect(group.querySelector(".answer-dot svg")?.getAttribute("class")).toContain("lucide-unlink");
  expect(container.textContent).toContain("1 of 2 parts stops and 1 cannot be reached.");
});

function Owner() {
  const [multiplier, setMultiplier] = useState("2");
  return (
    <StressStep
      {...props}
      stage="pick"
      question="traffic"
      multiplier={multiplier}
      onMultiplier={setMultiplier}
    />
  );
}

test("typing a number that matches a choice keeps it in the field", () => {
  render(<Owner />);
  const field = screen.getByLabelText<HTMLInputElement>("Your own number");
  fireEvent.change(field, { target: { value: "1" } });
  fireEvent.change(field, { target: { value: "10" } });
  expect(field.value).toBe("10");
  expect(screen.getByRole("button", { name: "10 times" }).getAttribute("aria-pressed")).toBe(
    "false",
  );
  fireEvent.click(screen.getByRole("button", { name: "5 times" }));
  expect(field.value).toBe("");
});

test("a reached part says its marks in words, and one without marks is unchanged", () => {
  const reach = (node_id: string, steps: number, marks?: string[]) => ({
    node_id,
    path: steps ? ["shop", node_id] : ["shop"],
    steps,
    sensitivity: "not_sensitive",
    crosses_tool_gateway: false,
    crosses_approval_step: false,
    ...(marks ? { marks } : {}),
  });
  const attack: Answer = {
    kind: "compromise",
    start: "shop",
    data: {
      reachable: [reach("shop", 0), reach("orders", 1, ["sensitive", "way_out", "made_up"])],
      possible: [],
      limits: [],
    },
  };
  const { container } = render(
    <StressStep {...props} stage="result" question="compromise" stress={attack} />,
  );
  expect(screen.getByText("Marked: Sensitive, Way out")).toBeTruthy();
  expect(container.textContent).not.toContain("made_up");
  expect(container.querySelectorAll(".answer-note")).toHaveLength(1);
});
