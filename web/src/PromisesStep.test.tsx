import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, test, vi } from "vitest";
import type { GraphData } from "./graph";
import { PromisesStep } from "./PromisesStep";
import type { Draft, PromiseItem } from "./promises";
import { usePromises } from "./usePromises";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const evidence = { source: "text", status: "stated" as const };
const graphOf = (...ids: string[]): GraphData => ({
  nodes: ids.map((id) => ({
    id,
    name: id,
    kind: "unknown",
    provider: "aws",
    region: null,
    evidence,
  })),
  connections: [],
});
const promise: PromiseItem = {
  id: "promise-1",
  kind: "never_reaches",
  sources: ["agent"],
  targets: ["data"],
};

function Screen({ graph, first = [promise] }: { graph: GraphData; first?: PromiseItem[] }) {
  const [promises, setPromises] = useState(first);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [opened, setOpened] = useState<string | null>(null);
  const answers = usePromises(graph, "original", promises);
  return (
    <PromisesStep
      graph={graph}
      promises={promises}
      onPromises={setPromises}
      answers={answers}
      draft={draft}
      onDraft={setDraft}
      opened={opened}
      onOpen={setOpened}
      canCorrect
      onPart={() => {}}
      onBack={() => {}}
    />
  );
}

/** A server whose answers arrive when the test says so. */
function slowServer() {
  const waiting: ((answer: string) => Promise<void>)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(
      () =>
        new Promise((resolve) => {
          waiting.push(async (answer) => {
            await act(async () => {
              resolve({
                ok: true,
                status: 200,
                json: async () => ({
                  answers: [
                    {
                      id: "promise-1",
                      answer,
                      ways: [{ path: ["agent", "data"] }],
                      missing: [],
                      relies_on: ["A fact."],
                      weakened: [],
                    },
                  ],
                }),
              });
              await new Promise((done) => setTimeout(done));
            });
          });
        }),
    ),
  );
  return waiting;
}

test("an old answer is marked, and a late one never replaces a newer one", async () => {
  const waiting = slowServer();
  const view = render(<Screen graph={graphOf("agent", "data")} />);
  expect(screen.getByText("Checking…")).toBeTruthy();
  await waiting[0]?.("holds");
  expect(screen.getByText("Holds")).toBeTruthy();

  view.rerender(<Screen graph={graphOf("agent", "data", "two")} />);
  expect(screen.getByText("Holds (old answer)")).toBeTruthy();
  view.rerender(<Screen graph={graphOf("agent", "data", "three")} />);
  await waiting[2]?.("broken");
  expect(screen.getByText("Broken")).toBeTruthy();
  expect(screen.getByText("1 promise broke with this change.")).toBeTruthy();
  await waiting[1]?.("holds");
  expect(screen.getByText("Broken")).toBeTruthy();
});

test("a promise whose part is gone says so and can get another part or be brought back", async () => {
  slowServer();
  await act(async () => {
    render(<Screen graph={graphOf("agent", "other")} />);
  });
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: /^Cannot be checked/ }));
  expect(screen.getByText(/not in this design/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Choose another part" }));
  expect(screen.getByRole("heading", { name: "What must be safe?" })).toBe(document.activeElement);
  fireEvent.click(screen.getByRole("button", { name: "Save the change" }));
  expect(screen.getByRole("alert").textContent).toMatch(/Choose a part first/);
  fireEvent.click(screen.getByRole("button", { name: "Other" }));
  fireEvent.click(screen.getByRole("button", { name: "Save the change" }));
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(screen.getByText("Agent can never reach Other")).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Remove" }));
  expect(screen.queryByText("Agent can never reach Other")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Bring it back" }));
  expect(screen.getByText("Agent can never reach Other")).toBeTruthy();
});

test("the focus goes back to the sentence after a place was chosen", () => {
  slowServer();
  render(<Screen graph={graphOf("agent", "data")} first={[]} />);
  fireEvent.click(screen.getByRole("button", { name: "… keeps working when … is lost" }));
  fireEvent.click(screen.getByRole("button", { name: "Agent" }));
  fireEvent.click(screen.getByRole("button", { name: /^Next/ }));
  fireEvent.click(screen.getByRole("button", { name: "Data" }));
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "What is lost? Data" }));
});

test("a promise that was brought back leaves no room for one more", async () => {
  slowServer();
  const many = Array.from({ length: 20 }, (_, index) => ({
    ...promise,
    id: `p${index}`,
    targets: [`part ${index}`],
  }));
  const graph = graphOf("agent", "data", ...many.flatMap(({ targets }) => targets));
  await act(async () => {
    render(<Screen graph={graph} first={many} />);
  });
  fireEvent.click(screen.getByRole("button", { name: /reach Part 19$/ }));
  fireEvent.click(screen.getByRole("button", { name: "Remove" }));
  fireEvent.click(screen.getByRole("button", { name: "Write another promise" }));
  fireEvent.click(screen.getByRole("button", { name: "… can never reach …" }));
  fireEvent.click(screen.getByRole("button", { name: "Bring it back" }));
  fireEvent.click(screen.getByRole("button", { name: "Agent" }));
  fireEvent.click(screen.getByRole("button", { name: /^Next/ }));
  fireEvent.click(screen.getByRole("button", { name: "Data" }));
  fireEvent.click(screen.getByRole("button", { name: "Check this promise" }));
  expect(screen.getByRole("alert").textContent).toMatch(/Remove one first/);
});

test("a server that cannot be reached is no answer, and can be asked again", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
  render(<Screen graph={graphOf("agent", "data")} />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/Could not reach the server/);
  expect(screen.getByText("Not checked")).toBeTruthy();
  const waiting = slowServer();
  fireEvent.click(screen.getByRole("button", { name: "Check again" }));
  await waiting[0]?.("holds");
  expect(screen.getByText("Holds")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a blank can be filled with a mark, and the server gets the mark", async () => {
  const fetch = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ answers: [] }) }));
  vi.stubGlobal("fetch", fetch);
  const graph = graphOf("agent", "vault");
  (graph.nodes[1] as GraphData["nodes"][number]).marks = [
    { name: "sensitive", evidence: { source: "Guessed from the type.", status: "inferred" } },
  ];
  render(<Screen graph={graph} first={[]} />);
  fireEvent.click(screen.getByRole("button", { name: "… can never reach …" }));
  fireEvent.click(screen.getByRole("button", { name: "Agent" }));
  fireEvent.click(screen.getByRole("button", { name: /^Next/ }));
  expect(screen.getByRole("list", { name: "Or all parts with a mark" })).toBeTruthy();
  fireEvent.click(
    screen.getByRole("button", { name: /^Something sensitive \(1 part marked now\)/ }),
  );
  expect(
    screen.getByRole("button", { name: "What must be safe? something sensitive" }),
  ).toBeTruthy();
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Check this promise" }));
  });
  const body = JSON.parse(
    (fetch.mock.calls.at(-1) as unknown as [string, { body: string }])[1].body,
  );
  expect(body.promises[0].targets).toEqual({ mark: "sensitive" });
  expect(body.graph.nodes[1].marks[0].name).toBe("sensitive");
});
