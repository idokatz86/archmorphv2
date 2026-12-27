import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { type Design, DesignFiles } from "./DesignFiles";

const limit = 5 * 1024 * 1024;
const design: Design = {
  formatVersion: 1,
  terraform: "",
  original: null,
  warnings: [],
  variant: null,
  variantDescription: "",
  version: "original",
  cloud: "azure",
  morphType: "cloud",
  failureType: "node",
  failureValue: "",
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

test("saves a design at the byte limit", () => {
  const createObjectURL = vi.fn().mockReturnValue("blob:design");
  vi.stubGlobal("URL", { createObjectURL, revokeObjectURL: vi.fn() });
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const padding = limit - new Blob([JSON.stringify(design)]).size;
  const atLimit = { ...design, terraform: "a".repeat(padding) };
  expect(new Blob([JSON.stringify(atLimit)]).size).toBe(limit);

  render(<DesignFiles design={atLimit} onOpen={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Save design" }));

  expect(createObjectURL).toHaveBeenCalledOnce();
  expect(click).toHaveBeenCalledOnce();
  expect(screen.getByRole("status").textContent).toBe("Design downloaded.");
});

test("rejects an oversized design in bytes without downloading or marking it saved", () => {
  const createObjectURL = vi.fn().mockReturnValue("blob:design");
  vi.stubGlobal("URL", { createObjectURL, revokeObjectURL: vi.fn() });
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const padding = limit - new Blob([JSON.stringify(design)]).size - 1;
  const oversized = { ...design, terraform: `${"a".repeat(padding)}é` };
  expect(JSON.stringify(oversized).length).toBe(limit);
  expect(new Blob([JSON.stringify(oversized)]).size).toBe(limit + 1);
  const { rerender } = render(<DesignFiles design={design} onOpen={vi.fn()} />);
  rerender(<DesignFiles design={oversized} onOpen={vi.fn()} />);

  fireEvent.click(screen.getByRole("button", { name: "Save design" }));

  expect(screen.getByRole("alert").textContent).toContain("larger than 5 MB");
  expect(createObjectURL).not.toHaveBeenCalled();
  expect(click).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Open design"), {
    target: { files: [new File(["{}"], "design.json", { type: "application/json" })] },
  });
  expect(confirm).toHaveBeenCalledWith("Discard unsaved work and open this design?");
});
