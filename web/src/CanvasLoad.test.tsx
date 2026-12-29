import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

const network = vi.hoisted(() => ({ offline: true }));

vi.mock("./GraphView", async (importOriginal) => {
  if (network.offline) throw new Error("offline");
  return importOriginal();
});

vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);

afterEach(cleanup);

const oneService = {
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
  warnings: [],
};

test("a canvas that cannot load keeps the workspace and can be tried again", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve({
        ok: true,
        headers: new Headers(),
        json: async () => (url === "/api/capture/terraform" ? oneService : []),
      }),
    ),
  );
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain(
    "The picture of your system could not load. Check your connection, then try again.",
  );
  expect(screen.getByRole("navigation", { name: "System tools" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();

  network.offline = false;
  fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
  await waitFor(() =>
    expect(document.querySelector('.react-flow__node[data-id="service"]')).not.toBeNull(),
  );
  expect(screen.queryByRole("alert")).toBeNull();
});
