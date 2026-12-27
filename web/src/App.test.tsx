import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);

afterEach(cleanup);

test("introduces the three steps and explains when a graph is needed", () => {
  render(<App />);
  expect(
    screen.getByRole("heading", { name: "Reshape any system. Test before you build." }),
  ).toBeTruthy();
  for (const step of ["Capture", "Morph", "Stress"]) {
    expect(screen.getByRole("heading", { name: step })).toBeTruthy();
  }
  expect(screen.getAllByText("Capture a graph with components first.")).toHaveLength(2);
  expect((screen.getByRole("button", { name: "Morph graph" }) as HTMLButtonElement).disabled).toBe(
    true,
  );
  expect(screen.getByText(/Remove secrets before submitting/)).toBeTruthy();
  expect(screen.getByText("Ship exports are planned.")).toBeTruthy();
});

test("preserves input and displays the server error and request ID on failure", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: false,
      headers: new Headers(),
      json: async () => ({ detail: "Invalid Terraform.", request_id: "request-123" }),
    }),
  );
  render(<App />);
  fireEvent.change(screen.getByLabelText("Terraform"), { target: { value: "invalid input" } });
  fireEvent.click(screen.getByRole("button", { name: "Capture Terraform" }));
  await waitFor(() =>
    expect(screen.getByRole("alert").textContent).toContain(
      "Invalid Terraform. Request ID: request-123",
    ),
  );
  expect((screen.getByLabelText("Terraform") as HTMLTextAreaElement).value).toBe("invalid input");
  fireEvent.click(screen.getByRole("button", { name: "Capture Terraform" }));
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
});

test("a late capture cannot replace a newer capture", async () => {
  const pending: ((response: unknown) => void)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise((resolve) => pending.push(resolve))),
  );
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Load example" }));
  fireEvent.click(screen.getByRole("button", { name: "Capture Terraform" }));
  expect(screen.getByRole("status").textContent).toContain("Working");
  fireEvent.click(screen.getByRole("button", { name: "Capture Terraform" }));
  const response = (name: string) => ({
    ok: true,
    headers: new Headers({ "X-Request-ID": name }),
    json: async () => ({
      nodes: [
        {
          id: name,
          name,
          kind: "service",
          provider: "aws",
          region: null,
          evidence: { source: "main.tf:1", status: "observed" },
        },
      ],
      connections: [],
      warnings: [],
    }),
  });
  await act(async () => pending[1]?.(response("newer")));
  expect(screen.getByText("Capture complete. Request ID: newer")).toBeTruthy();
  await act(async () => pending[0]?.(response("older")));
  expect(screen.getByText("Capture complete. Request ID: newer")).toBeTruthy();
  expect(screen.queryByText("Capture complete. Request ID: older")).toBeNull();
});
