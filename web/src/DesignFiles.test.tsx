import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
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

test("the saved message goes away after some seconds, and errors when closed", () => {
  vi.useFakeTimers();
  vi.stubGlobal("URL", { createObjectURL: vi.fn(() => "blob:design"), revokeObjectURL: vi.fn() });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const { rerender } = render(<DesignFiles design={design} onOpen={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Save design" }));
  expect(screen.getByRole("status").textContent).toBe("Design downloaded.");
  act(() => vi.advanceTimersByTime(4900));
  expect(screen.getByRole("status")).toBeTruthy();
  act(() => vi.advanceTimersByTime(100));
  expect(screen.queryByRole("status")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Save design" }));
  fireEvent.click(screen.getByRole("button", { name: "Close message" }));
  expect(screen.queryByRole("status")).toBeNull();

  const oversized = { ...design, terraform: "a".repeat(limit) };
  rerender(<DesignFiles design={oversized} onOpen={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Save design" }));
  act(() => vi.advanceTimersByTime(60_000));
  expect(screen.getByRole("alert").textContent).toContain("larger than 5 MB");
  fireEvent.click(screen.getByRole("button", { name: "Close message" }));
  expect(screen.queryByRole("alert")).toBeNull();
  vi.useRealTimers();
});
