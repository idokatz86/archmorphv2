import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { App } from "./App";

test("says that nothing is available yet", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: "Archmorph" })).toBeTruthy();
  expect(screen.getByText(/nothing to try yet/)).toBeTruthy();
});
