import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

test("keeps an empty capture editable", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      headers: new Headers(),
      json: async () => ({ nodes: [], connections: [], warnings: ["No parts found."] }),
    }),
  );
  render(<App />);
  const input = screen.getByRole("textbox", { name: "Terraform" }) as HTMLTextAreaElement;
  fireEvent.change(input, { target: { value: 'provider "aws" {}' } });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  expect(await screen.findByText("No parts found.")).toBeTruthy();
  expect(input.value).toBe('provider "aws" {}');
  expect(screen.queryByRole("navigation", { name: "System tools" })).toBeNull();
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: "A web application" },
  });
  expect(screen.getByText(/Reading this as a description/)).toBeTruthy();
});

test("sends Terraform with unquoted labels to the Terraform reader, never the model", () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise(() => {})),
  );
  render(<App />);
  const terraform = "# Shop\r\nprovider aws { }\r\nresource aws_a example {}\r\n";
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: terraform },
  });
  expect(screen.getByText(/Reading this as Terraform/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  const [path, init] = vi.mocked(fetch).mock.calls[0] ?? [];
  expect(path).toBe("/api/capture/terraform");
  expect(JSON.parse(String(init?.body))).toEqual({
    files: { "main.tf": terraform.replaceAll("\r\n", "\n") },
  });
});

test("a description over 20,000 characters is saved whole and the design opens", async () => {
  let saved: Blob | undefined;
  vi.spyOn(URL, "createObjectURL").mockImplementation((blob) => {
    saved = blob as Blob;
    return "blob:design";
  });
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const long = `A web shop ${"x".repeat(20_000)}`;
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: long },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save design" }));
  const text = await (saved as Blob).text();
  expect(JSON.parse(text).description).toBe(long);

  cleanup();
  render(<App />);
  fireEvent.change(screen.getByLabelText("Open design"), {
    target: { files: [new File([text], "design.json", { type: "application/json" })] },
  });
  expect(await screen.findByText("Design opened.")).toBeTruthy();
  expect((screen.getByRole("textbox", { name: "Description" }) as HTMLTextAreaElement).value).toBe(
    long,
  );
  expect(screen.getByText(/20,000 characters or fewer/)).toBeTruthy();
  expect(
    (screen.getByRole("button", { name: "Show my system" }) as HTMLButtonElement).disabled,
  ).toBe(true);
  vi.restoreAllMocks();
});

test("editing a pending description beyond the limit cancels its answer", async () => {
  let resolve: (response: unknown) => void = () => {};
  vi.stubGlobal(
    "fetch",
    vi.fn(
      () =>
        new Promise((done) => {
          resolve = done;
        }),
    ),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: "A web application" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  const signal = vi.mocked(fetch).mock.calls[0]?.[1]?.signal;
  fireEvent.change(screen.getByRole("textbox", { name: "Description" }), {
    target: { value: "x".repeat(20_001) },
  });
  expect(signal?.aborted).toBe(true);
  expect(screen.getByText(/20,000 characters or fewer/)).toBeTruthy();
  await act(async () =>
    resolve({
      ok: true,
      headers: new Headers(),
      json: async () => ({
        nodes: [
          {
            id: "late",
            name: "Late",
            kind: "x",
            provider: "aws",
            region: null,
            evidence: { source: "text", status: "stated" },
          },
        ],
        connections: [],
        warnings: [],
      }),
    }),
  );
  expect(screen.queryByRole("navigation", { name: "System tools" })).toBeNull();
});

test("shows uncertain parts in the workspace checklist and restores menu focus", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve({
        ok: true,
        headers: new Headers(),
        json: async () =>
          url === "/api/capture/terraform"
            ? {
                nodes: [
                  {
                    id: "uncertain",
                    name: "Unknown part",
                    kind: "unknown",
                    provider: "other",
                    region: null,
                    evidence: { source: "input", status: "inferred" },
                  },
                ],
                connections: [],
                warnings: [],
              }
            : [],
      }),
    ),
  );
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  fireEvent.click(await screen.findByRole("button", { name: "1 thing to check" }));
  expect(screen.getByText("Unknown part: inferred, unknown kind")).toBeTruthy();
  await waitFor(() => expect(document.querySelector(".graph-canvas")).toBeTruthy());
  fireEvent.keyDown(window, { key: "Escape" });
  const menu = screen.getByRole("button", { name: "Archmorph menu" });
  fireEvent.click(menu);
  fireEvent.click(screen.getByRole("button", { name: "View as a list" }));
  expect(document.activeElement).toBe(
    screen.getByRole("heading", { name: "Components and connections" }),
  );
  fireEvent.keyDown(window, { key: "Escape" });
  expect(document.activeElement).toBe(menu);
});

test("cancelling a description ignores an answer even if the request completes late", async () => {
  let resolve: (response: unknown) => void = () => {};
  vi.stubGlobal(
    "fetch",
    vi.fn(
      () =>
        new Promise((done) => {
          resolve = done;
        }),
    ),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: "A system" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  const signal = vi.mocked(fetch).mock.calls[0]?.[1]?.signal;
  fireEvent.click(screen.getByRole("button", { name: "Cancel capture" }));
  expect(signal?.aborted).toBe(true);
  await act(async () =>
    resolve({
      ok: true,
      headers: new Headers(),
      json: async () => ({
        nodes: [
          {
            id: "late",
            name: "Late answer",
            kind: "unknown",
            provider: "other",
            region: null,
            evidence: { source: "text", status: "inferred" },
          },
        ],
        connections: [],
        warnings: [],
      }),
    }),
  );
  expect(screen.queryByText("Late answer")).toBeNull();
  expect(screen.getByText("Capture cancelled.")).toBeTruthy();
});

test("starts with one input before showing workspace tools", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: "What do you want to build?" })).toBeTruthy();
  expect(screen.getByRole("textbox", { name: "Terraform" })).toBeTruthy();
  expect(screen.queryByRole("navigation", { name: "System tools" })).toBeNull();
  expect(screen.queryByText(/Reading this as/)).toBeNull();
});

test("workspace tools replace the open panel and Escape closes it", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve({
        ok: true,
        headers: new Headers(),
        json: async () =>
          url === "/api/capture/terraform"
            ? {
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
              }
            : [],
      }),
    ),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: 'resource "aws_instance" "example" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  await screen.findByRole("navigation", { name: "System tools" });
  fireEvent.click(await screen.findByRole("button", { name: /^Change$/ }));
  expect(document.activeElement).toBe(screen.getByRole("complementary", { name: "change panel" }));
  fireEvent.click(screen.getByRole("button", { name: /^Test$/ }));
  expect(screen.queryByRole("complementary", { name: "change panel" })).toBeNull();
  expect(document.activeElement).toBe(screen.getByRole("complementary", { name: "test panel" }));
  const part = await screen.findByTestId("rf__node-service");
  part.focus();
  fireEvent.click(part);
  expect(screen.getByRole("complementary", { name: "Service" })).toBeTruthy();
  fireEvent.keyDown(window, { key: "Escape" });
  expect(screen.queryByRole("complementary", { name: "test panel" })).toBeNull();
  expect(document.activeElement).toBe(part);
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  expect(document.activeElement).toBe(
    screen.getByRole("searchbox", { name: "Search by name or kind" }),
  );
  fireEvent.keyDown(window, { key: "Escape" });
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
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: "invalid input" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Change" }));
  fireEvent.change(screen.getByLabelText("Start from"), { target: { value: "terraform" } });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  await screen.findByText("Invalid Terraform.");
  fireEvent.click(screen.getByText("Details", { selector: "summary" }));
  expect(screen.getByText("Request ID: request-123")).toBeTruthy();
  expect((screen.getByRole("textbox", { name: "Terraform" }) as HTMLTextAreaElement).value).toBe(
    "invalid input",
  );
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
});

test("a late capture cannot replace a newer capture", async () => {
  const pending: ((response: unknown) => void)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise((resolve) => pending.push(resolve))),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: 'resource "aws_instance" "example" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  expect(
    within(screen.getByRole("region", { name: "Start your architecture" })).getByRole("status")
      .textContent,
  ).toContain("Working");
  fireEvent.click(screen.getByRole("button", { name: "Reading…" }));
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
  expect(screen.getByText("Newer")).toBeTruthy();
  await act(async () => pending[0]?.(response("older")));
  expect(screen.getByText("Newer")).toBeTruthy();
  expect(screen.queryByText("Older")).toBeNull();
});

test("only changes to an operation's inputs invalidate its pending response", async () => {
  const pending: ((response: unknown) => void)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      url === "/api/catalog"
        ? Promise.resolve({ ok: true, json: async () => [] })
        : new Promise((resolve) => pending.push(resolve)),
    ),
  );
  const graph = {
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
  };
  const response = (data: unknown) => ({
    ok: true,
    headers: new Headers(),
    json: async () => data,
  });
  render(<App />);
  fireEvent.change(screen.getByLabelText("Terraform"), {
    target: { value: 'resource "aws_instance" "first" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  expect(
    within(screen.getByRole("region", { name: "Start your architecture" })).getByRole("status")
      .textContent,
  ).toContain("Working");
  await act(async () => pending[0]?.(response({ ...graph, warnings: [] })));
  fireEvent.click(screen.getByRole("button", { name: /^Change$/ }));
  fireEvent.change(screen.getByLabelText("Cloud", { exact: true }), { target: { value: "gcp" } });
  fireEvent.click(screen.getByRole("button", { name: "Create new version" }));
  fireEvent.click(screen.getByRole("button", { name: /^Test$/ }));
  fireEvent.click(screen.getByRole("button", { name: /^What stops if something fails\?/ }));
  await act(async () => pending[1]?.(response({ graph })));
  fireEvent.click(screen.getByRole("button", { name: /^Change$/ }));
  expect(screen.getByText(/^The new version has 1 part\./)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Create new version" }));
  fireEvent.change(screen.getByLabelText("Cloud", { exact: true }), {
    target: { value: "aws" },
  });
  await act(async () => pending[2]?.(response({ graph, added: [{ node_id: "stale" }] })));
  expect(screen.queryByText(/ready for AI agents\./)).toBeNull();

  vi.spyOn(window, "confirm").mockReturnValue(true);
  fireEvent.click(screen.getByRole("button", { name: "Archmorph menu" }));
  fireEvent.click(screen.getByRole("button", { name: "Start from other text" }));
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  fireEvent.change(screen.getByLabelText("Terraform"), {
    target: { value: 'resource "aws_instance" "third" {}' },
  });
  await act(async () => pending[3]?.(response({ ...graph, warnings: ["stale"] })));
  expect(screen.queryByText("stale")).toBeNull();
});

test("zone failures are enabled only for the displayed graph with zones", async () => {
  const node = {
    id: "service",
    name: "Service",
    kind: "service",
    provider: "aws",
    region: "us-east-1",
    evidence: { source: "main.tf:1", status: "observed" },
  };
  const graph = { nodes: [node], connections: [] };
  const zonedGraph = { ...graph, nodes: [{ ...node, zones: ["us-east-1a"] }] };
  const stressResult = {
    affected: [],
    unknown: [],
    total: 1,
    affected_count: 0,
    unaffected_count: 1,
  };
  const reply = (data: unknown) => ({
    ok: true,
    headers: new Headers(),
    json: async () => data,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      if (url === "/api/capture/terraform")
        return Promise.resolve(reply({ ...graph, warnings: [] }));
      if (url === "/api/morph/cloud") return Promise.resolve(reply({ graph: zonedGraph }));
      if (url === "/api/stress/failure") return Promise.resolve(reply(stressResult));
      return Promise.resolve(reply([]));
    }),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: 'resource "aws_instance" "example" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  const failure = /^What stops if something fails\?/;
  fireEvent.click(await screen.findByRole("button", { name: /^Test$/ }));
  fireEvent.click(screen.getByRole("button", { name: failure }));
  expect(screen.queryByRole("list", { name: "Zones" })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: /^Change$/ }));
  fireEvent.click(screen.getByRole("button", { name: "Create new version" }));
  await screen.findByText(/^The new version has 1 part\./);
  fireEvent.click(screen.getByRole("button", { name: /^Test$/ }));
  fireEvent.click(screen.getByRole("button", { name: failure }));
  const zones = screen.getByRole("list", { name: "Zones" });
  fireEvent.click(within(zones).getByRole("button", { name: "Zone us-east-1a" }));
  expect(await screen.findByText("If zone us-east-1a goes down, no part stops.")).toBeTruthy();
  const stressCall = vi.mocked(fetch).mock.calls.find(([url]) => url === "/api/stress/failure");
  expect(JSON.parse(stressCall?.[1]?.body as string)).toEqual({
    graph: zonedGraph,
    failure: { type: "zone", value: "us-east-1a" },
  });

  fireEvent.click(screen.getByRole("button", { name: /^Original$/ }));
  expect(screen.queryByText("If zone us-east-1a goes down, no part stops.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: failure }));
  expect(screen.queryByRole("list", { name: "Zones" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "New version" }));
  fireEvent.click(screen.getByRole("button", { name: failure }));
  expect(screen.getByRole("list", { name: "Zones" })).toBeTruthy();
});

test("overlapping operations apply independently until their graph input changes", async () => {
  const pending: ((response: unknown) => void)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      url === "/api/catalog"
        ? Promise.resolve({ ok: true, json: async () => [] })
        : new Promise((resolve) => pending.push(resolve)),
    ),
  );
  const graph = {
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
  };
  const response = (data: unknown) => ({
    ok: true,
    headers: new Headers(),
    json: async () => data,
  });
  const result = { affected: [], unknown: [], total: 1, affected_count: 0, unaffected_count: 1 };
  const pickService = () =>
    fireEvent.click(
      within(screen.getByRole("list", { name: "Parts" })).getByRole("button", { name: "Service" }),
    );
  const answer = "If Service goes down, no part stops.";
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  await act(async () => pending[0]?.(response({ ...graph, warnings: [] })));

  fireEvent.click(screen.getByRole("button", { name: /^Test$/ }));
  fireEvent.click(screen.getByRole("button", { name: /^What stops if something fails\?/ }));
  pickService();
  fireEvent.click(screen.getByRole("button", { name: /^Change$/ }));
  fireEvent.click(screen.getByRole("button", { name: "Create new version" }));
  await act(async () => pending[1]?.(response(result)));
  expect(
    within(screen.getByRole("region", { name: "Change your system" })).getByRole("status")
      .textContent,
  ).toContain("Working");
  fireEvent.click(screen.getByRole("button", { name: /^Test$/ }));
  expect(screen.getByText(answer)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Try another part" }));
  pickService();
  await act(async () => pending[2]?.(response({ graph })));
  expect(screen.queryByText(answer)).toBeNull();
  await act(async () => pending[3]?.(response(result)));
  expect(screen.queryByText(answer)).toBeNull();
});

test("exports the displayed version, counts open decisions, and ignores stale exports", async () => {
  const pending: ((response: unknown) => void)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      url === "/api/catalog"
        ? Promise.resolve({ ok: true, json: async () => [] })
        : new Promise((resolve) => pending.push(resolve)),
    ),
  );
  const graph = {
    nodes: [
      {
        id: "service",
        name: "Service",
        kind: "aws_lambda_function",
        provider: "aws",
        region: null,
        evidence: { source: "main.tf:1", status: "observed" },
      },
    ],
    connections: [],
  };
  const variant = { ...graph, nodes: [{ ...graph.nodes[0], kind: "azurerm_linux_function_app" }] };
  const response = (data: unknown, ok = true) => ({
    ok,
    headers: new Headers({ "X-Request-ID": "req-ship" }),
    json: async () => data,
  });
  const copy = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: copy } });
  const result = (content: string) => ({
    message: "Not validated.",
    validated: false,
    files: {
      "main.tf": content,
      "decision.md":
        "## Unsupported nodes\n\n- unknown\n\n## Open decisions\n\n- TODO: configure settings.\n",
    },
  });
  const create = { name: /^Create (the )?files/ };
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  await act(async () => pending[0]?.(response({ ...graph, warnings: [] })));
  fireEvent.click(screen.getByRole("button", { name: /^Change$/ }));
  fireEvent.click(screen.getByRole("button", { name: "Create new version" }));
  await act(async () => pending[1]?.(response({ graph: variant })));
  fireEvent.click(screen.getByRole("button", { name: /^Export$/ }));
  fireEvent.click(screen.getByRole("button", create));
  const shipCalls = () => vi.mocked(fetch).mock.calls.filter(([url]) => url === "/api/ship");
  expect(JSON.parse(shipCalls()[0]?.[1]?.body as string)).toEqual({
    graph: variant,
  });

  fireEvent.click(screen.getByRole("button", { name: /^Original$/ }));
  fireEvent.click(screen.getByRole("button", create));
  expect(JSON.parse(shipCalls()[1]?.[1]?.body as string)).toEqual({ graph });
  await act(async () =>
    pending[3]?.(response(result("# TODO: configure providers\n<img src=x onerror=alert(1)>"))),
  );
  const ship = screen.getByRole("region", { name: "Files to build from" });
  expect(within(ship).getByText(/a starting point to review, not ready to deploy/)).toBeTruthy();
  expect(within(ship).getByText(/^1 decision is open\./)).toBeTruthy();
  expect(within(ship).getByRole("button", { name: "Download all" })).toBeTruthy();
  expect(ship.querySelectorAll("details.export-file:not([open])")).toHaveLength(2);
  expect(within(ship).getByText(/<img src=x onerror=alert\(1\)>/)).toBeTruthy();
  expect(ship.querySelector("img")).toBeNull();
  fireEvent.click(within(ship).getByRole("button", { name: "Copy main.tf" }));
  await waitFor(() =>
    expect(copy).toHaveBeenCalledWith("# TODO: configure providers\n<img src=x onerror=alert(1)>"),
  );
  expect(await within(ship).findByText("Copied main.tf.")).toBeTruthy();
  expect(within(ship).getByText("Not validated.")).toBeTruthy();
  expect(within(ship).queryByText("Request ID: req-ship")).toBeNull();
  await act(async () => pending[2]?.(response(result("stale export"))));
  expect(screen.queryByText("stale export")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "New version" }));
  expect(screen.queryByText(/<img src=x onerror=alert\(1\)>/)).toBeNull();
  fireEvent.click(screen.getByRole("button", create));
  fireEvent.click(screen.getByRole("button", create));
  await act(async () => pending[5]?.(response(result("newest export"))));
  await act(async () => pending[4]?.(response(result("older export"))));
  expect(screen.getByText("newest export")).toBeTruthy();
  expect(screen.queryByText("older export")).toBeNull();

  fireEvent.click(screen.getByRole("button", create));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  fireEvent.click(screen.getByRole("button", { name: "Archmorph menu" }));
  fireEvent.click(screen.getByRole("button", { name: "Start from other text" }));
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  await act(async () => pending[7]?.(response({ ...graph, warnings: [] })));
  await act(async () => pending[6]?.(response(result("obsolete graph export"))));
  expect(screen.queryByText("obsolete graph export")).toBeNull();
  expect(screen.queryByText("newest export")).toBeNull();
});

test("ship errors do not hide another step's status", async () => {
  const graph = {
    nodes: [
      {
        id: "service",
        name: "Service",
        kind: "aws_lambda_function",
        provider: "aws",
        region: null,
        evidence: { source: "main.tf:1", status: "observed" },
      },
    ],
    connections: [],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      if (url === "/api/ship")
        return Promise.resolve({
          ok: false,
          headers: new Headers(),
          json: async () => ({ detail: "Export unavailable.", request_id: "ship-error" }),
        });
      return Promise.resolve({
        ok: true,
        headers: new Headers(),
        json: async () =>
          url === "/api/capture/terraform"
            ? { ...graph, warnings: [] }
            : url === "/api/morph/cloud"
              ? { graph }
              : [],
      });
    }),
  );
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  await screen.findByRole("navigation", { name: "System tools" });
  fireEvent.click(screen.getByRole("button", { name: /^Change$/ }));
  fireEvent.click(screen.getByRole("button", { name: "Create new version" }));
  await screen.findByText(/^The new version has 1 part\./);
  fireEvent.click(screen.getByRole("button", { name: /^Export$/ }));
  fireEvent.click(screen.getByRole("button", { name: "Create files" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Export unavailable.");
  fireEvent.click(screen.getByText("Details", { selector: "summary" }));
  expect(screen.getByText("Request ID: ship-error")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /^Change$/ }));
  expect(screen.getByText(/^The new version has 1 part\./)).toBeTruthy();
});

test("a Test line shows its path, and Escape after opening a part from Compare returns to the tool button", async () => {
  const service = {
    id: "service",
    name: "Service",
    kind: "service",
    provider: "aws",
    region: null,
    evidence: { source: "main.tf:1", status: "observed" },
  };
  const answers: Record<string, unknown> = {
    "/api/capture/terraform": { nodes: [service], connections: [], warnings: [] },
    "/api/stress/failure": {
      affected: [{ node_id: "service", status: "failed", path: ["service"] }],
      unknown: [],
      total: 1,
      affected_count: 1,
      unaffected_count: 0,
    },
    "/api/morph/cloud": {
      graph: { nodes: [{ ...service, kind: "azure_service" }], connections: [] },
      report: { entries: [] },
    },
    "/api/compare": {
      nodes: {
        added: [],
        removed: [],
        changed: [{ id: "service", fields: { kind: { before: "service", after: "azure" } } }],
      },
      connections: { added: [], removed: [], changed: [] },
      evidence_changes: [],
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve({ ok: true, headers: new Headers(), json: async () => answers[url] ?? [] }),
    ),
  );
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  const tools = await screen.findByRole("navigation", { name: "System tools" });

  const test = within(tools).getByRole("button", { name: "Test" });
  test.focus();
  fireEvent.click(test);
  fireEvent.click(screen.getByRole("button", { name: /^What stops if something fails\?/ }));
  fireEvent.click(
    within(screen.getByRole("list", { name: "Parts" })).getByRole("button", { name: "Service" }),
  );
  expect(await screen.findByText("If Service goes down, 1 of 1 part stops.")).toBeTruthy();
  const sentence = screen.getByText("If Service goes down, 1 of 1 part stops.");
  expect(sentence.closest('[role="status"]')).toBeTruthy();
  const list = document.querySelector(".answer-list") as HTMLElement;
  expect(sentence.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  const line = screen.getByRole("button", { name: /^Service/, pressed: false });
  fireEvent.click(line);
  expect(line.getAttribute("aria-pressed")).toBe("true");
  expect(document.querySelector(".react-flow__node.impact-dimmed")).toBeNull();
  fireEvent.click(line);
  expect(line.getAttribute("aria-pressed")).toBe("false");

  fireEvent.click(within(tools).getByRole("button", { name: "Change" }));
  fireEvent.click(screen.getByRole("button", { name: "Create new version" }));
  await screen.findByRole("button", { name: "New version" });
  const compare = within(tools).getByRole("button", { name: "Compare" });
  compare.focus();
  fireEvent.click(compare);
  const changed = await screen.findByRole("region", { name: "Changed" });
  fireEvent.click(within(changed).getByRole("button", { name: /^Service/ }));
  expect(await screen.findByRole("heading", { level: 3, name: "Service" })).toBeTruthy();
  fireEvent.keyDown(window, { key: "Escape" });
  expect(document.activeElement).toBe(compare);
});

test("dark mode is a switch in the menu, kept in this browser, and light is the default", async () => {
  window.localStorage.removeItem("archmorph-theme");
  document.documentElement.dataset.theme = "light";
  const graph = {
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
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve({
        ok: true,
        headers: new Headers(),
        json: async () => (url === "/api/capture/terraform" ? graph : []),
      }),
    ),
  );
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  await screen.findByRole("navigation", { name: "System tools" });
  fireEvent.click(screen.getByRole("button", { name: "Archmorph menu" }));
  const dark = screen.getByRole("switch", { name: "Dark mode" });
  expect(dark.getAttribute("aria-checked")).toBe("false");
  fireEvent.click(dark);
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(window.localStorage.getItem("archmorph-theme")).toBe("dark");
  expect(dark.getAttribute("aria-checked")).toBe("true");
  fireEvent.click(dark);
  expect(document.documentElement.dataset.theme).toBe("light");
  expect(window.localStorage.getItem("archmorph-theme")).toBe("light");
});

test.each([
  [403, "This account may not use this Archmorph server.", /Ask the person who runs Archmorph/],
  [503, "Reading diagrams and descriptions is not set up on this server.", /Paste Terraform/],
  [
    503,
    "The reading service is busy. Please try again.",
    /^The reading service is busy\. Please try again\.$/,
  ],
  [
    429,
    "The AI limit for today is used up. It starts again at midnight UTC. Reading Terraform and all tests still work.",
    /^The AI limit for today is used up\. It starts again at midnight UTC\. Reading Terraform and all tests still work\.$/,
  ],
])("a %i error says what happened and what to do next", async (status, detail, next) => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: false,
      status,
      headers: new Headers(status === 429 ? { "Retry-After": "7200" } : {}),
      json: async () => ({ detail }),
    }),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: "A web shop with a database" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain(detail);
  expect(alert.textContent).toMatch(next);
});

test("no connection says to check the connection", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Could not reach the server. Check your connection, then try again.",
  );
});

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

test("with storage blocked, the dark mode switch still shows the dark page after it reopens", async () => {
  document.documentElement.dataset.theme = "light";
  const blocked = () => {
    throw new DOMException("blocked", "SecurityError");
  };
  const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked);
  const getItem = vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked);
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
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
  try {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
    await screen.findByRole("navigation", { name: "System tools" });
    fireEvent.click(screen.getByRole("button", { name: "Archmorph menu" }));
    fireEvent.click(screen.getByRole("switch", { name: "Dark mode" }));
    expect(document.documentElement.dataset.theme).toBe("dark");

    fireEvent.click(screen.getByRole("button", { name: "New" }));
    fireEvent.click(await screen.findByRole("button", { name: "Web shop on AWS" }));
    await screen.findByRole("navigation", { name: "System tools" });
    fireEvent.click(screen.getByRole("button", { name: "Archmorph menu" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(screen.getByRole("switch", { name: "Dark mode" }).getAttribute("aria-checked")).toBe(
      "true",
    );
  } finally {
    setItem.mockRestore();
    getItem.mockRestore();
    confirm.mockRestore();
    document.documentElement.dataset.theme = "light";
  }
});

test("a lowered panel keeps its content out of reach until it is raised", async () => {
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
  const tools = await screen.findByRole("navigation", { name: "System tools" });
  fireEvent.click(within(tools).getByRole("button", { name: "Test" }));
  const question = screen.getByRole("button", { name: /^What stops if something fails\?/ });
  expect(question.closest("[inert]")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Lower the panel" }));
  expect(question.closest("[inert]")).not.toBeNull();
  expect(screen.getByRole("button", { name: "Raise the panel" }).closest("[inert]")).toBeNull();
  expect(screen.getByRole("button", { name: "Close panel" }).closest("[inert]")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Raise the panel" }));
  expect(question.closest("[inert]")).toBeNull();
});

test("an open panel tells the canvas how tall it is, and a closed one does not", async () => {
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
  const tools = await screen.findByRole("navigation", { name: "System tools" });
  const shell = document.querySelector("main.workspace-shell") as HTMLElement;
  expect(shell.style.getPropertyValue("--sheet-height")).toBe("");
  fireEvent.click(within(tools).getByRole("button", { name: "Test" }));
  await waitFor(() => expect(shell.style.getPropertyValue("--sheet-height")).toBe("0px"));
  fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
  await waitFor(() => expect(shell.style.getPropertyValue("--sheet-height")).toBe(""));
});

test("corrections keep any part ID, are saved, and each Undo is announced again", async () => {
  const part = (id: string, name: string) => ({
    id,
    name,
    kind: "custom_thing",
    provider: "other",
    region: null,
    evidence: { source: "main.tf:1", status: "observed" },
  });
  const answers: Record<string, unknown> = {
    "/api/capture/terraform": {
      nodes: [part("__proto__", "Gate"), part("b", "Bee")],
      connections: [],
      warnings: [],
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve({ ok: true, headers: new Headers(), json: async () => answers[url] ?? [] }),
    ),
  );
  let saved: Blob | undefined;
  vi.spyOn(URL, "createObjectURL").mockImplementation((blob) => {
    saved = blob as Blob;
    return "blob:design";
  });
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  await screen.findByRole("navigation", { name: "System tools" });
  await waitFor(() => expect(document.querySelector(".graph-canvas")).toBeTruthy());
  const status = () => document.querySelector('.visually-hidden[role="status"]')?.textContent;

  async function correct(name: string, next: string) {
    fireEvent.click(screen.getByRole("button", { name: "Archmorph menu" }));
    fireEvent.click(screen.getByRole("button", { name: "View as a list" }));
    fireEvent.click(screen.getByRole("button", { name }));
    await screen.findByRole("heading", { level: 3, name });
    fireEvent.click(screen.getByRole("button", { name: "Correct this" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: next } });
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    await screen.findByRole("heading", { level: 3, name: next });
  }
  await correct("Gate", "Door");
  expect(status()).toBe("Corrected Door.\u00a0");
  await correct("Bee", "Wasp");
  expect(status()).toBe("Corrected Wasp.");

  fireEvent.click(screen.getByRole("button", { name: "Save design" }));
  const corrections = JSON.parse(await (saved as Blob).text()).corrections;
  expect(Object.keys(corrections)).toEqual(["__proto__", "b"]);
  expect(Object.entries(corrections)[0]).toEqual([
    "__proto__",
    { name: "Door", kind: "custom_thing", provider: "other" },
  ]);

  fireEvent.click(screen.getByRole("button", { name: "Undo" }));
  const first = status();
  fireEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(first?.startsWith("Correction undone.")).toBe(true);
  expect(status()?.startsWith("Correction undone.")).toBe(true);
  expect(status()).not.toBe(first);
  expect(await screen.findByRole("heading", { level: 3, name: "Bee" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Redo" }));
  expect(status()).toMatch(/^Correction redone\./);
  vi.restoreAllMocks();
});

test("compares a description with newer Terraform files without saving them", async () => {
  const part = {
    id: "web",
    name: "web",
    kind: "aws_instance",
    provider: "aws",
    region: null,
    evidence: { source: "main.tf:1", status: "observed" },
  };
  const ok = (data: unknown) => ({ ok: true, headers: new Headers(), json: async () => data });
  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
    if (path === "/api/capture/description")
      return ok({ nodes: [{ ...part, id: "app" }], connections: [], warnings: [] });
    if (path === "/api/capture/terraform") {
      const files = JSON.parse(String(init?.body)).files;
      if (files["main.tf"].includes("broken"))
        return {
          ok: false,
          status: 422,
          headers: new Headers(),
          json: async () => ({ detail: "main.tf:1: Could not read this Terraform." }),
        };
      return ok({ nodes: [part], connections: [], warnings: ["Newer warning"] });
    }
    return ok({
      nodes: { added: [part], removed: [{ ...part, id: "app" }], changed: [] },
      connections: { added: [], removed: [], changed: [] },
      evidence_changes: [],
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: "A web application" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  const tools = await screen.findByRole("navigation", { name: "System tools" });
  fireEvent.click(within(tools).getByRole("button", { name: "Compare" }));
  expect(screen.getByRole("radio", { name: "Newer files" })).toHaveProperty("checked", true);
  expect(screen.queryByRole("radio", { name: "The new version made here" })).toBeNull();
  expect(screen.getByText(/not read from Terraform, so names may not match/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Add a picture" })).toBeNull();

  const newer = screen.getByPlaceholderText("Paste the newer Terraform");
  fireEvent.change(newer, { target: { value: 'resource "aws_instance" "web" {}' } });
  fireEvent.click(screen.getByRole("button", { name: "Compare newer files" }));
  expect(await screen.findByText("The newer files add 1 part and remove 1.")).toBeTruthy();
  const compare = fetchMock.mock.calls.find(([path]) => path === "/api/compare");
  expect(Object.keys(JSON.parse(String(compare?.[1]?.body)).after)).toEqual([
    "nodes",
    "connections",
  ]);

  fireEvent.change(newer, { target: { value: "broken" } });
  fireEvent.click(screen.getByRole("button", { name: "Compare newer files" }));
  expect(await screen.findByText("Line 1: Could not read this Terraform.")).toBeTruthy();
  expect(screen.getByText("The newer files add 1 part and remove 1.")).toBeTruthy();
  expect(screen.getByText("Newer warning")).toBeTruthy();

  let saved = "";
  vi.spyOn(URL, "createObjectURL").mockImplementation((blob) => {
    void (blob as Blob).text().then((text) => {
      saved = text;
    });
    return "blob:design";
  });
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(saved).not.toBe(""));
  expect(saved).not.toContain('"id":"web"');
  expect(saved).not.toContain("resource");
  expect(saved).not.toContain("Newer warning");

  fireEvent.click(screen.getByRole("button", { name: "Use the newer files from now on" }));
  saved = "";
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(saved).not.toBe(""));
  expect(JSON.parse(saved).terraform).toBe('resource "aws_instance" "web" {}');
  vi.restoreAllMocks();
});

test("showing newer files keeps the design's test answer and gives it back", async () => {
  const part = {
    id: "service",
    name: "Service",
    kind: "service",
    provider: "aws",
    region: "us-east-1",
    zones: ["us-east-1a"],
    evidence: { source: "main.tf:1", status: "observed" },
  };
  const ok = (data: unknown) => ({ ok: true, headers: new Headers(), json: async () => data });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => {
      if (path === "/api/capture/terraform")
        return ok({ nodes: [part], connections: [], warnings: [] });
      if (path === "/api/stress/failure")
        return ok({ affected: [], unknown: [], total: 1, affected_count: 0, unaffected_count: 1 });
      return ok({
        nodes: { added: [], removed: [], changed: [] },
        connections: { added: [], removed: [], changed: [] },
        evidence_changes: [],
      });
    }),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: 'resource "aws_instance" "example" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  fireEvent.click(await screen.findByRole("button", { name: /^Test$/ }));
  fireEvent.click(screen.getByRole("button", { name: /^What stops if something fails\?/ }));
  const zones = screen.getByRole("list", { name: "Zones" });
  fireEvent.click(within(zones).getByRole("button", { name: "Zone us-east-1a" }));
  const answer = "If zone us-east-1a goes down, no part stops.";
  expect(await screen.findByText(answer)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: /^Compare$/ }));
  fireEvent.change(screen.getByPlaceholderText("Paste the newer Terraform"), {
    target: { value: 'resource "aws_instance" "example" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Compare newer files" }));
  await screen.findByRole("button", { name: "Use the newer files from now on" });
  fireEvent.click(screen.getByRole("button", { name: "Newer files" }));
  fireEvent.click(screen.getByRole("button", { name: /^Test$/ }));
  expect(screen.queryByText(answer)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^Original$/ }));
  expect(screen.getByText(answer)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Newer files" }));
  fireEvent.click(screen.getByRole("button", { name: /^Compare$/ }));
  fireEvent.click(screen.getByRole("button", { name: "Use the newer files from now on" }));
  fireEvent.click(screen.getByRole("button", { name: "Undo using the newer files" }));
  fireEvent.click(screen.getByRole("button", { name: /^Test$/ }));
  expect(screen.getByText(answer)).toBeTruthy();
});

test("newer files stay comparable after files without parts became the design", async () => {
  const part = {
    id: "web",
    name: "web",
    kind: "aws_instance",
    provider: "aws",
    region: null,
    evidence: { source: "main.tf:1", status: "observed" },
  };
  const ok = (data: unknown) => ({ ok: true, headers: new Headers(), json: async () => data });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path === "/api/capture/terraform") {
        const files = JSON.parse(String(init?.body)).files;
        const nodes = files["main.tf"].includes("aws_instance") ? [part] : [];
        return ok({ nodes, connections: [], warnings: [] });
      }
      return ok({
        nodes: { added: [], removed: [], changed: [] },
        connections: { added: [], removed: [], changed: [] },
        evidence_changes: [],
      });
    }),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: 'resource "aws_instance" "web" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  fireEvent.click(await screen.findByRole("button", { name: /^Compare$/ }));
  const newer = screen.getByPlaceholderText("Paste the newer Terraform");
  fireEvent.change(newer, { target: { value: 'variable "region" {}' } });
  fireEvent.click(screen.getByRole("button", { name: "Compare newer files" }));
  fireEvent.click(await screen.findByRole("button", { name: "Use the newer files from now on" }));

  fireEvent.change(screen.getByPlaceholderText("Paste the newer Terraform"), {
    target: { value: 'resource "aws_instance" "web" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Compare newer files" }));
  expect(
    await screen.findByRole("button", { name: "Use the newer files from now on" }),
  ).toBeTruthy();
  expect(screen.getByRole("navigation", { name: "System tools" })).toBeTruthy();
});

test("a mark that a person removed stays removed after the next correction", async () => {
  const part = {
    id: "gate",
    name: "Gate",
    kind: "custom_thing",
    provider: "other",
    region: null,
    marks: [{ name: "sensitive", evidence: { source: "Guessed.", status: "inferred" } }],
    evidence: { source: "main.tf:1", status: "observed" },
  };
  const ok = (data: unknown) => ({ ok: true, headers: new Headers(), json: async () => data });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ok({ nodes: [part], connections: [], warnings: [] })),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: 'resource "custom_thing" "gate" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  await screen.findByRole("navigation", { name: "System tools" });
  await waitFor(() => expect(document.querySelector(".graph-canvas")).toBeTruthy());
  fireEvent.click(screen.getByRole("button", { name: "Archmorph menu" }));
  fireEvent.click(screen.getByRole("button", { name: "View as a list" }));
  fireEvent.click(screen.getByRole("button", { name: /^Gate/ }));
  expect(document.querySelector(".part-mark-sources")).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Correct this" }));
  fireEvent.click(screen.getByRole("checkbox", { name: /Sensitive/ }));
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  await waitFor(() => expect(document.querySelector(".part-mark-sources")).toBeNull());

  fireEvent.click(await screen.findByRole("button", { name: "Correct this" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "Door" } });
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  await screen.findByRole("heading", { level: 3, name: "Door" });
  expect(document.querySelector(".part-mark-sources")).toBeNull();
});

test("an Undo while newer files are shown goes back to the design it changes", async () => {
  const part = {
    id: "gate",
    name: "Gate",
    kind: "custom_thing",
    provider: "other",
    region: null,
    evidence: { source: "main.tf:1", status: "observed" },
  };
  const ok = (data: unknown) => ({ ok: true, headers: new Headers(), json: async () => data });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => {
      if (path === "/api/capture/terraform")
        return ok({ nodes: [part], connections: [], warnings: [] });
      return ok({
        nodes: { added: [], removed: [], changed: [] },
        connections: { added: [], removed: [], changed: [] },
        evidence_changes: [],
      });
    }),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: 'resource "custom_thing" "gate" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show my system" }));
  await screen.findByRole("navigation", { name: "System tools" });
  await waitFor(() => expect(document.querySelector(".graph-canvas")).toBeTruthy());
  fireEvent.click(screen.getByRole("button", { name: "Archmorph menu" }));
  fireEvent.click(screen.getByRole("button", { name: "View as a list" }));
  fireEvent.click(screen.getByRole("button", { name: "Gate" }));
  fireEvent.click(await screen.findByRole("button", { name: "Correct this" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "Door" } });
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  await screen.findByRole("heading", { level: 3, name: "Door" });

  fireEvent.click(screen.getByRole("button", { name: /^Compare$/ }));
  fireEvent.change(screen.getByPlaceholderText("Paste the newer Terraform"), {
    target: { value: 'resource "custom_thing" "gate" {}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Compare newer files" }));
  await screen.findByRole("button", { name: "Use the newer files from now on" });
  fireEvent.click(screen.getByRole("button", { name: "Newer files" }));
  expect(screen.getByRole("button", { name: "Newer files" }).getAttribute("aria-pressed")).toBe(
    "true",
  );

  fireEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(screen.getByRole("button", { name: /^Original$/ }).getAttribute("aria-pressed")).toBe(
    "true",
  );
  expect(screen.getByRole("button", { name: "Newer files" }).getAttribute("aria-pressed")).toBe(
    "false",
  );
});

test("a changed design says what changed, opens its parts and goes back step by step", async () => {
  const part = (id: string, region: string | null = null) => ({
    id,
    name: id,
    kind: "azurerm_linux_web_app",
    provider: "azure",
    region,
    evidence: { source: "Proposed", status: "proposed" },
  });
  const notes = { title: "Shop", summary: "A shop.", assumptions: [], questions: [] };
  const designs = [
    [part("web"), part("db")],
    [part("web"), part("db", "westeurope"), part("cache")],
    [part("web"), part("db", "westeurope")],
  ];
  const compares: { before: { nodes: unknown[] }; after: { nodes: unknown[] } }[] = [];
  let designCount = 0;
  const ok = (data: unknown) => ({ ok: true, headers: new Headers(), json: async () => data });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path === "/api/design") {
        const nodes = designs[designCount++];
        return ok({ nodes, connections: [], warnings: [], design: notes });
      }
      compares.push(JSON.parse(String(init?.body)));
      if (compares.length === 2)
        return { ok: false, status: 500, headers: new Headers(), json: async () => ({}) };
      return ok({
        nodes: {
          added: [part("cache")],
          removed: [],
          changed: [{ id: "db", fields: { region: { before: null, after: "westeurope" } } }],
        },
        connections: { added: [], removed: [], changed: [] },
        evidence_changes: [],
      });
    }),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: "Build a shop" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Design it" }));
  await screen.findByRole("heading", { name: "Shop" });
  expect(screen.queryByRole("button", { name: /Go back/ })).toBeNull();

  const wish = () => screen.getByRole("textbox", { name: "What should be different?" });
  fireEvent.change(wish(), { target: { value: "Add a cache" } });
  fireEvent.click(screen.getByRole("button", { name: "Change the design" }));
  expect(await screen.findByText("1 part added, 1 changed.")).toBeTruthy();
  expect(compares[0]?.before.nodes).toHaveLength(2);
  expect(compares[0]?.after.nodes).toHaveLength(3);
  const changes = screen.getByRole("region", { name: "What the change did" });
  expect(within(changes).getByRole("button", { name: "Cache" })).toBeTruthy();
  expect(screen.getByText("Undo: Add a cache")).toBeTruthy();

  // When the comparison fails, the changed design stays.
  fireEvent.change(wish(), { target: { value: "Remove the cache" } });
  fireEvent.click(screen.getByRole("button", { name: "Change the design" }));
  expect(
    await screen.findByText("The design was changed, but the differences could not be shown."),
  ).toBeTruthy();
  expect(screen.getByText("Undo: Remove the cache")).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Go back to the design before" }));
  expect(await screen.findByText("Undo: Add a cache")).toBeTruthy();
  expect(screen.queryByRole("region", { name: "What the change did" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Go back to the design before" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: /Go back/ })).toBeNull());
  expect(compares).toHaveLength(2);
});

test("going back keeps the last 10 changes and drops the oldest", async () => {
  const notes = { title: "Shop", summary: "A shop.", assumptions: [], questions: [] };
  let designCount = 0;
  const ok = (data: unknown) => ({ ok: true, headers: new Headers(), json: async () => data });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => {
      if (path === "/api/design") {
        const nodes = [
          {
            id: `part${designCount}`,
            name: `part${designCount++}`,
            kind: "azurerm_linux_web_app",
            provider: "azure",
            region: null,
            evidence: { source: "Proposed", status: "proposed" },
          },
        ];
        return ok({ nodes, connections: [], warnings: [], design: notes });
      }
      return ok({
        nodes: { added: [], removed: [], changed: [] },
        connections: { added: [], removed: [], changed: [] },
        evidence_changes: [],
      });
    }),
  );
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: "Build a shop" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Design it" }));
  await screen.findByRole("heading", { name: "Shop" });

  const wish = () => screen.getByRole("textbox", { name: "What should be different?" });
  for (let step = 1; step <= 11; step++) {
    fireEvent.change(wish(), { target: { value: `Change ${step}` } });
    fireEvent.click(screen.getByRole("button", { name: "Change the design" }));
    expect(await screen.findByText(`Undo: Change ${step}`)).toBeTruthy();
  }
  for (let step = 11; step >= 2; step--) {
    expect(screen.getByText(`Undo: Change ${step}`)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Go back to the design before" }));
    if (step > 2) expect(await screen.findByText(`Undo: Change ${step - 1}`)).toBeTruthy();
  }
  // The first change fell out of the 10 steps, so the design after it stays.
  await waitFor(() => expect(screen.queryByRole("button", { name: /Go back/ })).toBeNull());
  expect(screen.queryByText("Undo: Change 1")).toBeNull();
});

test("the report of a proposed design carries its notes, and that of a file does not", async () => {
  vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:report");
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const notes = {
    title: "Shop",
    summary: "A shop.",
    assumptions: ["One region."],
    questions: [{ question: "Which database?", options: ["SQL", "Cosmos"], chosen: "SQL" }],
  };
  const nodes = [
    {
      id: "web",
      name: "web",
      kind: "azurerm_linux_web_app",
      provider: "azure",
      area: "Front",
      evidence: { source: "It serves the shop.", status: "proposed" },
    },
  ];
  const ok = (data: unknown) => ({ ok: true, headers: new Headers(), json: async () => data });
  const fetchMock = vi.fn(async (path: string) => {
    if (path === "/api/report") return ok({ name: "decision-report.html", html: "<p>x</p>" });
    const design = path === "/api/design" ? { design: notes } : {};
    return ok({ nodes, connections: [], warnings: [], ...design });
  });
  vi.stubGlobal("fetch", fetchMock);
  const reportBody = async () => {
    fireEvent.click(screen.getByRole("button", { name: /^Export$/ }));
    fireEvent.click(screen.getByRole("button", { name: "Download the report" }));
    await screen.findByText(/The report was downloaded/);
    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
    const [, init] = calls.filter(([path]) => path === "/api/report").at(-1) ?? [];
    return JSON.parse(String(init?.body));
  };

  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Terraform" }), {
    target: { value: "Build a shop" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Design it" }));
  await screen.findByRole("heading", { name: "Shop" });
  expect((await reportBody()).notes).toEqual(notes);

  cleanup();
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  await screen.findByTestId("rf__node-web");
  expect(await reportBody()).not.toHaveProperty("notes");
});

test("Export keeps the result marks that were shown, and no others", async () => {
  const service = {
    id: "service",
    name: "Service",
    kind: "service",
    provider: "aws",
    region: null,
    evidence: { source: "main.tf:1", status: "observed" },
  };
  const answers: Record<string, unknown> = {
    "/api/capture/terraform": { nodes: [service], connections: [], warnings: [] },
    "/api/stress/failure": {
      affected: [{ node_id: "service", status: "failed", path: ["service"] }],
      unknown: [],
      total: 1,
      affected_count: 1,
      unaffected_count: 0,
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve({ ok: true, headers: new Headers(), json: async () => answers[url] ?? [] }),
    ),
  );
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  const tools = await screen.findByRole("navigation", { name: "System tools" });
  fireEvent.click(within(tools).getByRole("button", { name: "Test" }));
  fireEvent.click(screen.getByRole("button", { name: /^What stops if something fails\?/ }));
  fireEvent.click(
    within(screen.getByRole("list", { name: "Parts" })).getByRole("button", { name: "Service" }),
  );
  await screen.findByText("If Service goes down, 1 of 1 part stops.");
  const marked = () => document.querySelectorAll(".graph-node.impact-bad").length;
  await waitFor(() => expect(marked()).toBe(1));

  fireEvent.click(screen.getByRole("button", { name: /^Export$/ }));
  expect(marked()).toBe(1);
  fireEvent.click(within(tools).getByRole("button", { name: "Search" }));
  expect(marked()).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: /^Export$/ }));
  expect(marked()).toBe(0);
});

test("the name of the system belongs to one design", async () => {
  const service = {
    id: "service",
    name: "Service",
    kind: "service",
    provider: "aws",
    region: null,
    evidence: { source: "main.tf:1", status: "observed" },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve({
        ok: true,
        headers: new Headers(),
        json: async () =>
          url === "/api/capture/terraform"
            ? { nodes: [service], connections: [], warnings: [] }
            : [],
      }),
    ),
  );
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  await screen.findByRole("navigation", { name: "System tools" });
  fireEvent.click(screen.getByRole("button", { name: /^Export$/ }));
  const name = () =>
    screen.getByRole("textbox", { name: "Name of the system" }) as HTMLInputElement;
  fireEvent.change(name(), { target: { value: "Old shop" } });
  expect(name().value).toBe("Old shop");

  fireEvent.click(screen.getByRole("button", { name: "Archmorph menu" }));
  fireEvent.click(screen.getByRole("button", { name: "Start from other text" }));
  fireEvent.click(screen.getByRole("button", { name: "Web shop on AWS" }));
  await screen.findByRole("navigation", { name: "System tools" });
  fireEvent.click(screen.getByRole("button", { name: /^Export$/ }));
  expect(name().value).toBe("");
});
