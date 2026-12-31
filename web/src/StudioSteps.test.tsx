import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { MorphResult } from "./DesignFiles";
import type { Catalog, GraphData, GraphNode } from "./graph";
import { AgentAccessForm, Sources } from "./StudioSteps";

afterEach(cleanup);

test("names the publisher of each source, with a number when there are several", () => {
  render(
    <Sources
      urls={[
        "https://docs.aws.amazon.com/a.html",
        "https://learn.microsoft.com/c",
        "https://aws.amazon.com/b",
        "https://notmicrosoft.com/d",
      ]}
    />,
  );
  fireEvent.click(screen.getByText("Sources (4)"));
  expect(screen.getAllByRole("link").map((link) => link.firstChild?.textContent)).toEqual([
    "AWS 1",
    "AWS 2",
    "Microsoft",
    "notmicrosoft.com",
  ]);
  expect(screen.getByRole("link", { name: /^Microsoft documentation/ })).toHaveProperty(
    "href",
    "https://learn.microsoft.com/c",
  );
});

const evidence = { source: "main.tf:1", status: "observed" as const };
const part = (id: string) =>
  ({ id, name: id, kind: "db", provider: "aws", region: null, zones: [], evidence }) as GraphNode;
const design: GraphData = {
  nodes: [part("orders"), part("carts")],
  connections: [
    { id: "old", source: "gateway", target: "orders", kind: "sends_to", evidence },
  ] as GraphData["connections"],
};
const databases: Catalog = new Map([
  ["db", { capability: "data", capabilityName: "db", serviceName: "Database" }],
]);

function showAccess(variant: Partial<MorphResult>) {
  const onSave = vi.fn();
  render(
    <AgentAccessForm
      original={design}
      catalog={databases}
      variant={{
        graph: design,
        covered: [
          { part: "archmorph_tool_gateway", name: "Gateway", node_id: "gateway", reason: "Yes." },
        ],
        ...variant,
      }}
      onSave={onSave}
      loading={false}
    />,
  );
  return onSave;
}

test("without a choice, a part that the gateway already used stays as in the design", () => {
  const onSave = showAccess({ can_use: ["orders", "carts"], access: { orders: "write" } });
  const none = (name: string) =>
    (screen.getByLabelText(name) as HTMLSelectElement).options[0]?.textContent;
  expect(none("Orders")).toBe("As in your design");
  expect(none("Carts")).toBe("Nothing");
  fireEvent.change(screen.getByLabelText("Orders"), { target: { value: "" } });
  fireEvent.change(screen.getByLabelText("Carts"), { target: { value: "read" } });
  fireEvent.click(screen.getByRole("button", { name: "Save what agents may use" }));
  expect(onSave).toHaveBeenCalledWith({ carts: "read" });
});

test("says what agents already reach, also when there is nothing to choose", () => {
  showAccess({ can_use: [], already_reached: ["orders"] });
  expect(screen.getByText(/already there let them reach Orders/)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});
