import { afterEach, expect, test, vi } from "vitest";
import { capabilityMap, type GraphData } from "./graph";
import {
  changedAnswers,
  checkPromises,
  chooseMark,
  emptyBlank,
  gapsOf,
  goneParts,
  isPromises,
  lossChoices,
  type PromiseAnswer,
  type PromiseItem,
  promiseFrom,
  promiseMarks,
  promiseSentence,
  samePromise,
  suggestPromises,
  takenParts,
  togglePart,
  type Verdict,
  waySteps,
} from "./promises";

const evidence = { source: "text", status: "stated" as const };
const node = (id: string, kind = "unknown", more = {}) => ({
  id,
  name: id,
  kind,
  provider: "aws" as const,
  region: null,
  evidence,
  ...more,
});
const link = (source: string, target: string, kind: "needs" | "sends_to" | "unknown") => ({
  id: `${source}-${target}`,
  source,
  target,
  kind,
  evidence,
});
const answer = (more: Partial<PromiseAnswer>): PromiseAnswer => ({
  id: "p",
  answer: "broken",
  ways: [],
  missing: [],
  checked_parts: 0,
  checked_ways: 0,
  relies_on: [],
  weakened: [],
  ...more,
});
const name = (id: string) => id.toUpperCase();
const keeps: PromiseItem = {
  id: "p",
  kind: "keeps_working",
  parts: ["shop"],
  loss: { type: "any_zone" },
};

afterEach(() => vi.unstubAllGlobals());

test("writes a promise as one sentence", () => {
  const sentence = promiseSentence(
    { id: "p", kind: "never_carries_out", sources: ["a", "b"], data: ["c"], exits: ["d"] },
    name,
  );
  expect(sentence).toBe("A or B can never read C and send it to D");
  // The promise breaks when one of them stops, so the sentence says "and".
  expect(promiseSentence({ ...keeps, parts: ["a", "b"] } as PromiseItem, name)).toBe(
    "A and B keep working when any one zone is lost",
  );
  expect(
    promiseSentence({ ...keeps, loss: { type: "zone", value: "1", region: "westeurope" } }, name),
  ).toBe("SHOP keeps working when zone 1 of westeurope is lost");
});

test("the two sides of a promise cannot share a part, but data may also be a way out", () => {
  const draft = {
    id: null,
    kind: "never_carries_out" as const,
    lists: {},
    loss: null,
    blank: null,
  };
  const one = togglePart(draft, "sources", "a");
  expect(togglePart(one, "data", "a")).toBe(one);
  const two = togglePart(togglePart(one, "data", "b"), "exits", "b");
  expect(two.lists).toEqual({ sources: ["a"], data: ["b"], exits: ["b"] });
  expect([...takenParts(two, "sources")]).toEqual(["b"]);
  expect(emptyBlank(two)).toBeNull();
  expect(emptyBlank(togglePart(two, "data", "b"))).toBe("data");
});

test("explains each step of a failure by what the link means", () => {
  const graph: GraphData = {
    nodes: [node("db"), node("shop"), node("page"), node("lb")],
    connections: [
      link("shop", "db", "needs"),
      link("shop", "page", "sends_to"),
      link("lb", "shop", "sends_to"),
    ],
  };
  const lost = { type: "zone" as const, value: "us-east-1a" };
  const steps = (path: string[], status: "failed" | "unreachable") =>
    waySteps(graph, keeps, answer({ lost, status }), { path }).map((step) => step.text);
  expect(steps(["db", "shop", "page"], "unreachable")).toEqual([
    "Zone us-east-1a is lost, and Db runs only there.",
    "Shop needs Db, so it stops.",
    "Page gets its requests from Shop, so it cannot be reached.",
  ]);
  expect(steps(["db", "shop", "lb"], "failed").at(-1)).toBe(
    "Lb sends its requests only to parts that stop, such as Shop, so it stops.",
  );
});

test("does not invent a link where a long way was cut", () => {
  const ids = Array.from({ length: 20 }, (_, index) => `n${index}`);
  const graph: GraphData = { nodes: ids.map((id) => node(id)), connections: [] };
  const way = { path: ids, path_shortened: true };
  const reach: PromiseItem = { id: "p", kind: "never_reaches", sources: ["n0"], targets: ["n19"] };
  const texts = (promise: PromiseItem) =>
    waySteps(graph, promise, answer({ status: "failed" }), way).map((step) => step.text);
  expect(texts(reach)[10]).toBe("After several more parts, the way goes on to N10.");
  expect(texts(reach)[9]).toBe("N8 leads to N9.");
  expect(texts(keeps)[10]).toBe("After several more parts, N10 is hit too.");
});

test("names the missing fact and the part where it can be added", () => {
  const graph: GraphData = {
    nodes: [
      node("a"),
      node("b"),
      node("vm", "azurerm_linux_virtual_machine", { provider: "azure", zones: ["1"] }),
    ],
    connections: [link("a", "b", "unknown")],
  };
  const reach: PromiseItem = { id: "p", kind: "never_reaches", sources: ["a"], targets: ["b"] };
  const gaps = (promise: PromiseItem, missing: PromiseAnswer["missing"]) =>
    gapsOf(graph, promise, answer({ answer: "cannot_tell", missing }));
  expect(gaps(reach, [{ link_id: "a-b", fact: "" }])[0]).toMatchObject({
    part: "a",
    text: "We do not know what the link from A to B means.",
  });
  expect(gaps(reach, [{ node_id: "b", fact: "" }])[0]?.text).toMatch(/where B sends/);
  expect(gaps(keeps, [{ node_id: "b", fact: "" }])[0]?.text).toMatch(/the zone of B/);
  // An Azure zone is known, but only its region says which one it is.
  expect(gaps(keeps, [{ node_id: "vm", fact: "" }])[0]?.text).toMatch(/the region of Vm/);
  const marks = promiseMarks(
    graph,
    reach,
    answer({ answer: "cannot_tell", missing: [{ link_id: "a-b", fact: "" }] }),
  );
  expect(marks.lines.map(({ id }) => id)).toEqual(["a", "b"]);
  expect(marks.paths).toEqual([{ path: ["a", "b"], tone: "info" }]);
});

test("suggests at most three promises that fit, and none twice", () => {
  const graph: GraphData = {
    nodes: [
      node("agent", "archmorph_agent_runtime"),
      node("data", "aws_db_instance"),
      node("mail", "archmorph_external"),
      node("app", "aws_lambda_function", { zones: ["us-east-1a"] }),
    ],
    connections: [],
  };
  const catalog = capabilityMap({
    capabilities: [
      {
        name: "function",
        services: { aws: { name: "Lambda", terraform_type: "aws_lambda_function" } },
      },
    ],
  });
  const first = suggestPromises(graph, catalog, []);
  expect(first.map(({ kind }) => kind)).toEqual([
    "never_carries_out",
    "only_with_approval",
    "keeps_working",
  ]);
  // The agent may never send anything sensitive out, whichever parts carry those marks.
  expect(first[0]).toEqual({
    id: "suggestion-1",
    kind: "never_carries_out",
    sources: ["agent"],
    data: { mark: "sensitive" },
    exits: { mark: "way_out" },
  });
  expect(promiseSentence(first[0] as PromiseItem, name)).toBe(
    "AGENT can never read something sensitive and send it out",
  );
  expect(isPromises(first)).toBe(true);
  const later = suggestPromises(graph, catalog, first);
  expect(later.map(({ kind }) => kind)).toEqual(["never_reaches"]);
  expect(suggestPromises({ nodes: [node("x")], connections: [] }, catalog, [])).toEqual([]);
});

test("an Azure zone says its region when there are several", () => {
  const vm = (id: string, region: string | null) =>
    node(id, "azurerm_linux_virtual_machine", { provider: "azure", region, zones: ["1"] });
  const one = lossChoices({ nodes: [vm("a", "westeurope")], connections: [] });
  expect(one).toContainEqual({ type: "zone", value: "1" });
  const two = lossChoices({
    nodes: [vm("a", "westeurope"), vm("b", "northeurope"), vm("c", null)],
    connections: [],
  });
  expect(two.filter(({ type }) => type === "zone")).toEqual([
    { type: "zone", value: "1", region: "northeurope" },
    { type: "zone", value: "1", region: "westeurope" },
  ]);
  expect(lossChoices({ nodes: [node("a")], connections: [] })).toEqual([]);
});

test("refuses saved promises that are not as the server takes them", () => {
  expect(isPromises([keeps])).toBe(true);
  for (const wrong of [
    {},
    [{ ...keeps, parts: [] }],
    [{ ...keeps, parts: ["a", "a"] }],
    [{ ...keeps, extra: 1 }],
    [{ ...keeps, id: "x".repeat(257) }],
    [{ ...keeps, parts: ["א".repeat(129)] }],
    [{ ...keeps, loss: { type: "zone" } }],
    [{ ...keeps, loss: { type: "any_zone", value: "1" } }],
    [{ ...keeps, loss: { type: "region", value: "a", region: "b" } }],
    [{ ...keeps, kind: "always_fast" }],
    [keeps, keeps],
    Array.from({ length: 21 }, (_, index) => ({ ...keeps, id: `p${index}` })),
  ])
    expect(isPromises(wrong)).toBe(false);
});

test("one promise that cannot be asked does not hide the others", async () => {
  const graph: GraphData = { nodes: [node("shop")], connections: [] };
  const good = { ...keeps, id: "good", loss: { type: "node" as const, value: "shop" } };
  const gone: PromiseItem = { ...keeps, id: "gone", parts: ["old"] };
  const noZone = { ...keeps, id: "zone" };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_path: string, init: RequestInit) => {
      const asked = JSON.parse(String(init.body)).promises as PromiseItem[];
      expect(asked).not.toContainEqual(gone);
      return asked.some(({ id }) => id === "zone")
        ? {
            ok: false,
            status: 422,
            json: async () => ({ detail: "Promise zone: the design has no zone to lose." }),
          }
        : { ok: true, status: 200, json: async () => ({ answers: [answer({ id: "good" })] }) };
    }),
  );
  expect(goneParts(gone, graph)).toEqual(["old"]);
  const verdicts = await checkPromises(graph, [good, noZone, gone], new AbortController().signal);
  expect(verdicts.get("good")?.answer).toBe("broken");
  expect(verdicts.get("zone")).toMatchObject({ answer: "no_answer" });
  expect(verdicts.get("gone")).toMatchObject({ answer: "no_answer" });
});

test("says which answers changed, and nothing about the others", () => {
  const map = (...answers: [string, Verdict["answer"]][]) =>
    new Map(answers.map(([id, value]) => [id, { id, answer: value } as Verdict]));
  const before = map(["a", "holds"], ["b", "holds"], ["c", "broken"], ["d", "broken"]);
  const after = map(
    ["a", "broken"],
    ["b", "broken"],
    ["c", "holds"],
    ["d", "broken"],
    ["e", "broken"],
  );
  expect(changedAnswers(before, after, "with this change")).toBe(
    "2 promises broke, and 1 promise now holds with this change.",
  );
  expect(changedAnswers(before, before, "with this change")).toBe("");
});

test("a blank may hold all parts with a mark, and the server gets the mark", () => {
  const draft = {
    id: null,
    kind: "never_reaches" as const,
    lists: { sources: ["a"] },
    loss: null,
    blank: "targets" as const,
  };
  expect(chooseMark(draft, "sources", "sensitive")).toBe(draft);
  const marked = chooseMark(togglePart(draft, "targets", "b"), "targets", "sensitive");
  expect(marked.lists.targets).toEqual({ mark: "sensitive" });
  expect(marked.blank).toBeNull();
  expect(emptyBlank(marked)).toBeNull();
  const promise = promiseFrom(marked, "p") as PromiseItem;
  expect(JSON.parse(JSON.stringify(promise))).toEqual({
    id: "p",
    kind: "never_reaches",
    sources: ["a"],
    targets: { mark: "sensitive" },
  });
  expect(promiseSentence(promise, name)).toBe("A can never reach something sensitive");
  expect(isPromises([promise])).toBe(true);
  // A part chosen after the mark takes its place.
  expect(togglePart(marked, "targets", "c").lists.targets).toEqual(["c"]);
  const other = (targets: unknown) => ({ ...promise, targets }) as PromiseItem;
  expect(samePromise(promise, other({ mark: "way_out" }))).toBe(false);
  expect(samePromise(promise, { ...promise, id: "q" })).toBe(true);
  expect(samePromise(promise, other(["x"]))).toBe(false);
  expect(
    promiseSentence(
      { id: "p", kind: "never_reaches", sources: ["a"], targets: { mark: "open_to_outsiders" } },
      name,
    ),
  ).toBe("A can never reach a part open to outsiders");
  // A mark names no part, so it is never gone.
  expect(goneParts(promise, { nodes: [node("a")], connections: [] })).toEqual([]);
  // Saved promises of the old shape still load, and marks only where the server takes them.
  expect(isPromises([{ ...promise, targets: ["b"] }])).toBe(true);
  for (const wrong of [
    { ...promise, targets: { mark: "secret" } },
    { ...promise, targets: { mark: "sensitive", more: 1 } },
    { ...promise, sources: { mark: "sensitive" } },
    { ...promise, kind: "only_with_approval" },
    { ...keeps, parts: { mark: "sensitive" } },
  ])
    expect(isPromises([wrong])).toBe(false);
});

test("a mark that no part has is said as the server says it", () => {
  const graph: GraphData = { nodes: [node("a")], connections: [] };
  const promise: PromiseItem = {
    id: "p",
    kind: "never_reaches",
    sources: ["a"],
    targets: { mark: "sensitive" },
  };
  const fact = "No part in the design is marked sensitive.";
  const [gap] = gapsOf(graph, promise, answer({ answer: "cannot_tell", missing: [{ fact }] }));
  expect(gap).toMatchObject({ part: "", text: fact });
  expect(gap?.help).toMatch(/Correct this/);
});
