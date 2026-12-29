import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { CorrectPart } from "./CorrectPart";
import {
  applyCorrections,
  capabilityMap,
  type GraphData,
  type GraphNode,
  isCorrections,
  isGraph,
} from "./graph";

afterEach(cleanup);

const reading: GraphData = {
  nodes: [
    {
      id: "vm",
      name: "web",
      kind: "azurerm_windows_virtual_machine",
      provider: "azure",
      region: null,
      evidence: { source: "main.tf:3", status: "observed" },
    },
    {
      id: "odd",
      name: "odd",
      kind: "custom_thing",
      provider: "other",
      region: null,
      evidence: { source: "picture", status: "inferred" },
    },
  ],
  connections: [],
};

const catalog = capabilityMap({
  capabilities: [
    {
      name: "virtual_machine",
      services: {
        azure: {
          name: "Azure Virtual Machines",
          terraform_type: "azurerm_linux_virtual_machine",
          other_types: ["azurerm_windows_virtual_machine"],
        },
      },
    },
    { name: "queue", services: { aws: { name: "Amazon SQS", terraform_type: "aws_sqs_queue" } } },
  ],
  products: [],
});

test("corrections sit on top of the reading, which is never changed", () => {
  const before = structuredClone(reading);
  const corrected = applyCorrections(reading, {
    vm: { name: "jobs", kind: "aws_sqs_queue", provider: "aws" },
  });
  expect(reading).toEqual(before);
  expect(corrected.nodes[0]).toMatchObject({
    id: "vm",
    name: "jobs",
    kind: "aws_sqs_queue",
    provider: "aws",
    evidence: { status: "stated" },
  });
  expect(corrected.nodes[1]).toBe(reading.nodes[1]);
  expect(isGraph(corrected)).toBe(true);
});

test("saved corrections must name a part of the reading and only a name, a type and a cloud", () => {
  const ok = { name: "jobs", kind: "unknown", provider: "azure" };
  expect(isCorrections({ vm: ok }, reading)).toBe(true);
  expect(isCorrections({}, null)).toBe(true);
  expect(isCorrections({ gone: ok }, reading)).toBe(false);
  expect(isCorrections({ vm: { ...ok, name: " " } }, reading)).toBe(false);
  expect(isCorrections({ vm: { name: "a", kind: "b" } }, reading)).toBe(false);
  expect(isCorrections({ vm: { ...ok, provider: "moon" } }, reading)).toBe(false);
  expect(isCorrections({ vm: { ...ok, region: "x" } }, reading)).toBe(false);
  expect(isCorrections({ vm: { ...ok, name: "a".repeat(201) } }, reading)).toBe(false);
  expect(isCorrections([], reading)).toBe(false);
});

test("a corrected name keeps a type the catalog lists under another name", () => {
  const onSave = vi.fn();
  render(
    <CorrectPart
      node={reading.nodes[0] as GraphNode}
      catalog={catalog}
      onSave={onSave}
      onCancel={vi.fn()}
    />,
  );
  expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Name" }));
  expect(
    (screen.getByRole("radio", { name: "Azure Virtual Machines" }) as HTMLInputElement).checked,
  ).toBe(true);
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: " api " } });
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  expect(onSave).toHaveBeenCalledWith({
    name: "api",
    kind: "azurerm_windows_virtual_machine",
    provider: "azure",
  });
});

test("the type is searched and chosen from the catalog, or something else", () => {
  const onSave = vi.fn();
  render(
    <CorrectPart
      node={reading.nodes[1] as GraphNode}
      catalog={catalog}
      onSave={onSave}
      onCancel={vi.fn()}
    />,
  );
  expect((screen.getByRole("radio", { name: "Something else" }) as HTMLInputElement).checked).toBe(
    true,
  );
  fireEvent.change(screen.getByRole("searchbox", { name: "Search products" }), {
    target: { value: "sqs" },
  });
  expect(screen.queryByRole("radio", { name: "Azure Virtual Machines" })).toBeNull();
  fireEvent.click(screen.getByRole("radio", { name: "Amazon SQS" }));
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  // A product of another cloud moves the part to that cloud.
  expect(onSave).toHaveBeenLastCalledWith({ name: "odd", kind: "aws_sqs_queue", provider: "aws" });

  fireEvent.click(screen.getByRole("radio", { name: "Something else" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  expect(screen.getByText("Enter a name for this part.")).toBeTruthy();
  expect(onSave).toHaveBeenCalledTimes(1);
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "even" } });
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  // "Something else" keeps the cloud as it was read.
  expect(onSave).toHaveBeenLastCalledWith({
    name: "even",
    kind: "custom_thing",
    provider: "other",
  });
});
