import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { App } from "./App";

test("explains the planned architecture actions without presenting controls", () => {
  render(<App />);

  expect(
    screen.getByRole("heading", { level: 1, name: "Reshape any system. Test before you build." }),
  ).toBeTruthy();
  expect(
    screen.getByText(/One live model of a system that you can reshape in any direction/),
  ).toBeTruthy();
  expect(
    screen.getByRole("heading", { level: 2, name: "Four actions. One live model." }),
  ).toBeTruthy();

  for (const action of ["Capture", "Morph", "Stress", "Ship"]) {
    expect(screen.getByRole("heading", { level: 3, name: action })).toBeTruthy();
  }
  expect(screen.getByText(/observed, inferred or stated by the user/)).toBeTruthy();
  expect(screen.getAllByText("Planned")).toHaveLength(4);
  expect(screen.getByText("These capabilities are planned.")).toBeTruthy();
  expect(document.querySelectorAll("main")).toHaveLength(1);
  expect(document.querySelectorAll("a, button, [role='button']")).toHaveLength(0);
});

test("preserves the action list semantics when markers are hidden", () => {
  const { container } = render(<App />);

  const list = within(container).getByRole("list");
  expect(list.getAttribute("role")).toBe("list");
  expect(within(list).getAllByRole("listitem")).toHaveLength(4);
});
