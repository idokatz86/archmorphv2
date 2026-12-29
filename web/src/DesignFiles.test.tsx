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

test("opens a design whose connections have a kind, keeps it, and refuses bad connection fields", async () => {
  const read = { source: "main.tf", status: "observed" as const };
  const part = (id: string) => ({
    id,
    name: id,
    kind: "aws_lb",
    provider: "aws" as const,
    region: "eu",
    evidence: read,
  });
  const withConnection = (connection: Record<string, unknown>) => ({
    ...design,
    original: {
      nodes: [part("front"), part("shop")],
      connections: [{ id: "c1", source: "front", target: "shop", evidence: read, ...connection }],
    },
  });
  const openFile = async (data: unknown) => {
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Open design"), {
        target: { files: [new File([JSON.stringify(data)], "design.json")] },
      });
    });
  };
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const onOpen = vi.fn();
  render(<DesignFiles design={design} onOpen={onOpen} />);

  await openFile(withConnection({}));
  await openFile(withConnection({ kind: "sends_to", kind_status: "stated" }));
  expect(onOpen).toHaveBeenCalledTimes(2);
  expect(onOpen.mock.lastCall?.[0].original.connections[0]).toMatchObject({
    kind: "sends_to",
    kind_status: "stated",
  });

  for (const bad of [{ kind: "calls" }, { kind_status: "guessed" }, { protocol: "https" }]) {
    await openFile(withConnection(bad));
    expect(screen.getByRole("alert").textContent).toContain("invalid data");
  }
  expect(onOpen).toHaveBeenCalledTimes(2);
});

test("opens a report with sources, but refuses one that is not an ordinary web link", async () => {
  const report = (source: string) => ({
    ...design,
    original: { nodes: [], connections: [] },
    variant: {
      graph: { nodes: [], connections: [] },
      report: {
        entries: [
          {
            node_id: "db",
            original_kind: "a",
            new_kind: "b",
            verdict: "works_with_changes",
            differences: ["Different."],
            location_required: true,
            sources: [source],
          },
        ],
      },
    },
  });
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const onOpen = vi.fn();
  render(<DesignFiles design={design} onOpen={onOpen} />);
  for (const source of ["https://learn.microsoft.com/a", "javascript:alert(1)", "not a link"]) {
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Open design"), {
        target: { files: [new File([JSON.stringify(report(source))], "design.json")] },
      });
    });
  }
  expect(onOpen).toHaveBeenCalledTimes(1);
});
