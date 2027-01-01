import { type Line, namer, plural, type TagKind } from "./answers";
import {
  type Catalog,
  type GraphData,
  type GraphNode,
  type HighlightPath,
  isMarkName,
  isRecord,
  linkKind,
  type MarkName,
  productOf,
} from "./graph";

/** The same limits as the server. */
export const maxPromises = 20;
export const maxPromiseParts = 20;
const maxIdBytes = 256;
/** An ID as the server takes it. It counts the bytes of the ID as written in JSON. */
const isId = (value: unknown): value is string =>
  typeof value === "string" &&
  !!value.trim() &&
  new TextEncoder().encode(JSON.stringify(value)).length - 2 <= maxIdBytes;

export type Loss = {
  type: "node" | "zone" | "region" | "any_zone";
  value?: string;
  region?: string;
};
/** All parts with this mark. */
export type MarkFill = { mark: MarkName };
/** What stands in a blank for parts: some parts, or all parts with a mark. */
export type Fill = string[] | MarkFill;
/** Something that must always be true, as the server takes it. */
export type PromiseItem = { id: string } & (
  | { kind: "never_reaches"; sources: string[]; targets: Fill }
  | { kind: "only_with_approval"; sources: string[]; targets: string[] }
  | { kind: "never_carries_out"; sources: string[]; data: Fill; exits: Fill }
  | { kind: "keeps_working"; parts: string[]; loss: Loss }
);
export type PromiseKind = PromiseItem["kind"];
export type PartBlank = "sources" | "targets" | "data" | "exits" | "parts";
export type Blank = PartBlank | "loss";

/** Whether a blank may be filled with a mark instead of parts. */
export function canMark(kind: PromiseKind, blank: Blank) {
  return kind === "never_reaches"
    ? blank === "targets"
    : kind === "never_carries_out" && (blank === "data" || blank === "exits");
}
/** The parts that stand in a blank. A mark names no part by itself. */
export const idsOf = (fill: Fill | undefined): string[] => (Array.isArray(fill) ? fill : []);
export const markOf = (fill: Fill | undefined): MarkName | undefined =>
  fill && !Array.isArray(fill) ? fill.mark : undefined;
/** A mark as it stands in a sentence. */
export const markPhrases: Record<MarkName, string> = {
  sensitive: "something sensitive",
  open_to_outsiders: "a part open to outsiders",
  way_out: "a way out",
};
/** A promise that is being written. Every blank may still be empty. */
export type Draft = {
  /** The promise that is changed, or null for a new one. */
  id: string | null;
  kind: PromiseKind;
  lists: Partial<Record<PartBlank, Fill>>;
  loss: Loss | null;
  /** The blank that the person fills in now. */
  blank: Blank | null;
};

type Way = { path: string[]; path_shortened?: boolean };
export type PromiseAnswer = {
  id: string;
  answer: "holds" | "broken" | "cannot_tell";
  ways: Way[];
  lost?: { type: "node" | "zone" | "region"; value: string; region?: string | null };
  status?: "failed" | "unreachable";
  missing: { link_id?: string; node_id?: string; fact: string }[];
  checked_parts: number;
  checked_ways: number;
  relies_on: string[];
  weakened: string[];
};
/** An answer, or why there is none. */
export type Verdict = PromiseAnswer | { id: string; answer: "no_answer"; reason: string };

/** Each sentence with its blanks, and the words that stand in an empty blank. */
export const sentences: Record<PromiseKind, (string | [Blank, string])[]> = {
  never_reaches: [["sources", "these parts"], " can never reach ", ["targets", "these parts"]],
  only_with_approval: [
    ["sources", "these parts"],
    " can reach ",
    ["targets", "these parts"],
    " only when a person approves",
  ],
  never_carries_out: [
    ["sources", "these parts"],
    " can never read ",
    ["data", "this data"],
    " and send it to ",
    ["exits", "these parts"],
  ],
  keeps_working: [["parts", "these parts"], " keeps working when ", ["loss", "this"], " is lost"],
};
export const kinds = Object.keys(sentences) as PromiseKind[];

export function blanksOf(kind: PromiseKind): Blank[] {
  return sentences[kind].flatMap((piece) => (typeof piece === "string" ? [] : [piece[0]]));
}

function listOf(promise: PromiseItem, blank: PartBlank): Fill {
  return (promise as unknown as Record<PartBlank, Fill | undefined>)[blank] ?? [];
}

function partsOf(promise: PromiseItem): string[] {
  const lost = promise.kind === "keeps_working" && promise.loss.type === "node";
  return [
    ...blanksOf(promise.kind).flatMap((blank) =>
      blank === "loss" ? [] : idsOf(listOf(promise, blank)),
    ),
    ...(lost && promise.loss.value ? [promise.loss.value] : []),
  ];
}

export function lossWords(loss: Loss, name: (id: string) => string) {
  if (loss.type === "any_zone") return "any one zone";
  if (loss.type === "node") return name(loss.value ?? "");
  const place = `${loss.type} ${loss.value}`;
  return loss.region ? `${place} of ${loss.region}` : place;
}

function listWords(names: string[], word: "and" | "or") {
  return names.length > 1
    ? `${names.slice(0, -1).join(", ")} ${word} ${names[names.length - 1]}`
    : (names[0] ?? "");
}

/** What stands in a blank, or an empty text. */
export function blankWords(
  value: { lists: Partial<Record<PartBlank, Fill>>; loss: Loss | null },
  blank: Blank,
  name: (id: string) => string,
) {
  if (blank === "loss") return value.loss ? lossWords(value.loss, name) : "";
  const mark = markOf(value.lists[blank]);
  if (mark) return blank === "exits" && mark === "way_out" ? "out" : markPhrases[mark];
  // One of the parts is enough to break a promise, so all of them must keep working.
  return listWords(idsOf(value.lists[blank]).map(name), blank === "parts" ? "and" : "or");
}

/** The words between the blanks, for one part or for several, or for a way out. */
export function wordsBetween(piece: string, value: { lists: Draft["lists"] }) {
  if (markOf(value.lists.exits) === "way_out") return piece.replace(/ to $/, " ");
  return idsOf(value.lists.parts).length > 1 ? piece.replace("keeps", "keep") : piece;
}

export function draftOf(promise: PromiseItem): Draft {
  const lists = Object.fromEntries(
    blanksOf(promise.kind).flatMap((blank) =>
      blank === "loss" ? [] : [[blank, listOf(promise, blank)]],
    ),
  );
  const loss = promise.kind === "keeps_working" ? promise.loss : null;
  return { id: promise.id, kind: promise.kind, lists, loss, blank: null };
}

export function promiseSentence(promise: PromiseItem, name: (id: string) => string) {
  const draft = draftOf(promise);
  return sentences[promise.kind]
    .map((piece) =>
      typeof piece === "string" ? wordsBetween(piece, draft) : blankWords(draft, piece[0], name),
    )
    .join("");
}

/** The parts of other blanks that cannot stand in this one, because both would be the same. */
export function takenParts(draft: Draft, blank: PartBlank): Set<string> {
  const others = blank === "sources" ? blanksOf(draft.kind) : ["sources"];
  return new Set(
    others.flatMap((other) =>
      other === blank || other === "loss" ? [] : idsOf(draft.lists[other as PartBlank]),
    ),
  );
}

/** A part that is chosen takes the place of a mark. */
export function togglePart(draft: Draft, blank: PartBlank, id: string): Draft {
  const list = idsOf(draft.lists[blank]);
  if (!list.includes(id) && (takenParts(draft, blank).has(id) || list.length >= maxPromiseParts))
    return draft;
  const next = list.includes(id) ? list.filter((other) => other !== id) : [...list, id];
  return { ...draft, lists: { ...draft.lists, [blank]: next } };
}

/** Fills a blank with all parts that have a mark, in place of the parts chosen before. */
export function chooseMark(draft: Draft, blank: PartBlank, mark: MarkName): Draft {
  if (!canMark(draft.kind, blank)) return draft;
  return { ...draft, lists: { ...draft.lists, [blank]: { mark } }, blank: null };
}

export function emptyBlank(draft: Draft): Blank | null {
  return (
    blanksOf(draft.kind).find((blank) =>
      blank === "loss"
        ? !draft.loss
        : !markOf(draft.lists[blank]) && !idsOf(draft.lists[blank]).length,
    ) ?? null
  );
}

/** A complete draft as a promise. Unfinished drafts give null. */
export function promiseFrom(draft: Draft, id: string): PromiseItem | null {
  if (emptyBlank(draft)) return null;
  const lists = Object.fromEntries(
    blanksOf(draft.kind).flatMap((blank) =>
      blank === "loss" ? [] : [[blank, draft.lists[blank]]],
    ),
  );
  return {
    id,
    kind: draft.kind,
    ...lists,
    ...(draft.kind === "keeps_working" ? { loss: draft.loss } : {}),
  } as PromiseItem;
}

export function newPromiseId(promises: PromiseItem[]) {
  const used = new Set(promises.map((promise) => promise.id));
  let number = promises.length + 1;
  while (used.has(`promise-${number}`)) number += 1;
  return `promise-${number}`;
}

const sameSet = (a: string[], b: string[]) =>
  a.length === b.length && a.every((item) => b.includes(item));
const sameFill = (a: Fill, b: Fill) =>
  Array.isArray(a) && Array.isArray(b) ? sameSet(a, b) : markOf(a) === markOf(b);

export function samePromise(a: PromiseItem, b: PromiseItem) {
  if (a.kind !== b.kind) return false;
  return blanksOf(a.kind).every((blank) =>
    blank === "loss"
      ? JSON.stringify(draftOf(a).loss) === JSON.stringify(draftOf(b).loss)
      : sameFill(listOf(a, blank), listOf(b, blank)),
  );
}

/** What a zone or a region of this design can be lost as. */
export function lossChoices(graph: GraphData): Loss[] {
  const zones = new Map<string, Loss>();
  const azureRegions = new Set<string>();
  for (const node of graph.nodes)
    if (node.provider === "azure" && node.zones?.length && node.region)
      azureRegions.add(node.region);
  for (const node of graph.nodes)
    for (const zone of node.zones ?? []) {
      // An Azure zone is a number, so it says which region it is in when there are several.
      if (node.provider === "azure" && !node.region) continue;
      const region =
        node.provider === "azure" && azureRegions.size > 1 ? (node.region ?? undefined) : undefined;
      zones.set(`${region ?? ""} ${zone}`, {
        type: "zone",
        value: zone,
        ...(region ? { region } : {}),
      });
    }
  const regions = [...new Set(graph.nodes.flatMap((node) => (node.region ? [node.region] : [])))];
  const hasZones = graph.nodes.some((node) => node.zones?.length);
  return [
    ...(hasZones ? [{ type: "any_zone" } as const] : []),
    ...[...zones.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([, loss]) => loss),
    ...regions.sort().map((value) => ({ type: "region", value }) as const),
  ];
}

/** Parts that a promise names and that this design does not have. */
export function goneParts(promise: PromiseItem, graph: GraphData): string[] {
  const ids = new Set(graph.nodes.map((node) => node.id));
  return [...new Set(partsOf(promise).filter((id) => !ids.has(id)))];
}

// The same types as in the attack test of the server.
const agents = new Set([
  "archmorph_agent_runtime",
  "aws_bedrockagentcore_agent_runtime",
  "azurerm_cognitive_account_project",
  "google_vertex_ai_reasoning_engine",
]);
const keepsRecords = new Set([
  "postgresql_database",
  "key_value_database",
  "object_storage",
  "file_storage",
  "data_warehouse",
]);
const databaseKind =
  /(_db_instance|_rds_cluster|_sql_database_instance|mssql_database|mysql_flexible_server|cosmosdb_account|docdb_cluster)$/;

/** Up to three promises that fit this design, by fixed rules. Nothing is added by itself. */
export function suggestPromises(
  graph: GraphData,
  catalog: Catalog | undefined,
  promises: PromiseItem[],
): PromiseItem[] {
  const first = (test: (node: GraphNode) => boolean) => graph.nodes.find(test)?.id;
  const agent = first((node) => agents.has(node.kind));
  const data = first(
    (node) =>
      keepsRecords.has(productOf(catalog, node)?.capabilityName ?? "") ||
      databaseKind.test(node.kind),
  );
  const outside = first((node) => node.kind === "archmorph_external" && node.id !== agent);
  // The system at the end of the way matters more than the edge of the network before it.
  const senders = new Set(graph.connections.map((link) => link.source));
  const inCompany = (node: GraphNode) => node.kind === "archmorph_on_premises";
  const company = first((node) => inCompany(node) && !senders.has(node.id)) ?? first(inCompany);
  const app = first(
    (node) =>
      productOf(catalog, node)?.capability === "runs" &&
      node.id !== agent &&
      !agents.has(node.kind),
  );
  const found: PromiseItem[] = [];
  const add = (promise: Omit<PromiseItem, "id"> & Record<string, unknown>) =>
    found.push({ ...promise, id: `suggestion-${found.length + 1}` } as PromiseItem);
  if (agent)
    add({
      kind: "never_carries_out",
      sources: [agent],
      data: { mark: "sensitive" },
      exits: { mark: "way_out" },
    });
  if (agent && data && outside)
    add({ kind: "never_carries_out", sources: [agent], data: [data], exits: [outside] });
  const precious = company ?? data;
  if (agent && precious) add({ kind: "only_with_approval", sources: [agent], targets: [precious] });
  const main = app ?? agent;
  if (main && graph.nodes.some((node) => node.zones?.length))
    add({ kind: "keeps_working", parts: [main], loss: { type: "any_zone" } });
  if (outside && data) add({ kind: "never_reaches", sources: [outside], targets: [data] });
  return found
    .filter((promise) => !promises.some((other) => samePromise(other, promise)))
    .slice(0, 3);
}

export type Step = { id: string; text: string };

/** Each step of a way in one sentence. The first says where it starts. */
export function waySteps(
  graph: GraphData,
  promise: PromiseItem,
  answer: PromiseAnswer,
  way: Way,
): Step[] {
  const name = namer(graph);
  const kindOf = (source: string, target: string) => {
    const found = graph.connections.filter(
      (link) => link.source === source && link.target === target,
    );
    return found.map(linkKind);
  };
  const [start, ...rest] = way.path;
  if (start === undefined) return [];
  // The server leaves out the middle of a long way, so the parts around it have no link.
  const afterGap = way.path_shortened ? way.path.length / 2 - 1 : -1;
  if (promise.kind !== "keeps_working") {
    return [
      { id: start, text: `It starts at ${name(start)}.` },
      ...rest.map((id, index) => {
        if (index === afterGap)
          return { id, text: `After several more parts, the way goes on to ${name(id)}.` };
        const before = way.path[index] as string;
        const direct = kindOf(before, id);
        const verb = direct.includes("sends_to")
          ? "sends requests to"
          : direct.includes("needs")
            ? "uses"
            : "leads to";
        return { id, text: `${name(before)} ${verb} ${name(id)}.` };
      }),
    ];
  }
  const lost = answer.lost;
  const first =
    !lost || lost.type === "node"
      ? `${name(start)} is lost.`
      : `${lossWords({ type: lost.type, value: lost.value, region: lost.region ?? undefined }, name)} is lost, and ${name(start)} runs only there.`;
  return [
    { id: start, text: first.replace(/^./, (letter) => letter.toLocaleUpperCase()) },
    ...rest.map((id, index) => {
      if (index === afterGap)
        return { id, text: `After several more parts, ${name(id)} is hit too.` };
      const before = way.path[index] as string;
      const last = index === rest.length - 1;
      const needs = kindOf(id, before);
      let text: string;
      if (needs.includes("needs")) text = `${name(id)} needs ${name(before)}, so it stops.`;
      else if (needs.includes("placed_in"))
        text = `${name(id)} runs inside ${name(before)}, so it stops.`;
      else if (kindOf(before, id).includes("sends_to"))
        text =
          last && answer.status === "failed"
            ? `${name(id)} stops too.`
            : `${name(id)} gets its requests from ${name(before)}, so it cannot be reached.`;
      else if (needs.includes("sends_to"))
        text = `${name(id)} sends its requests only to parts that stop, such as ${name(before)}, so it stops.`;
      else text = `${name(id)} stops because of ${name(before)}.`;
      return { id, text };
    }),
  ];
}

export type Gap = { key: string; part: string; text: string; help: string };

/** What is missing to answer, in words, with the part where the person can add it. */
export function gapsOf(graph: GraphData, promise: PromiseItem, answer: PromiseAnswer): Gap[] {
  const name = namer(graph);
  const nodes = new Map(graph.nodes.map((node) => [node.id, node]));
  return answer.missing.map((item) => {
    const link = graph.connections.find((connection) => connection.id === item.link_id);
    if (link)
      return {
        key: `link ${link.id}`,
        part: link.source,
        text: `We do not know what the link from ${name(link.source)} to ${name(link.target)} means.`,
        help: `Open ${name(link.source)} and say what the link means.`,
      };
    // A fact about the whole design, such as a mark that no part has.
    if (!item.node_id)
      return {
        key: `fact ${item.fact}`,
        part: "",
        text: item.fact,
        help: "Open a part, choose Correct this and add the mark, if a part has it.",
      };
    const id = item.node_id;
    const node = nodes.get(id);
    const key = `part ${id}`;
    if (promise.kind !== "keeps_working")
      return {
        key,
        part: id,
        text: `We do not know where ${name(id)} sends the requests that it gets.`,
        help: `Open ${name(id)} and add the link to the next part.`,
      };
    const place =
      promise.loss.type === "node"
        ? ""
        : promise.loss.type === "region" || (node?.provider === "azure" && node.zones?.length)
          ? "region"
          : "zone";
    return {
      key,
      part: id,
      text: place
        ? `We do not know the ${place} of ${name(id)}.`
        : `We do not know whether ${name(id)} keeps working.`,
      help: place
        ? `Say it in your Terraform or your text, and read it again. It cannot be added here yet.`
        : `Open ${name(id)} and check its links.`,
    };
  });
}

/** The marks on the picture for one promise. */
export function promiseMarks(
  graph: GraphData,
  promise: PromiseItem,
  answer: PromiseAnswer,
): { lines: Pick<Line, "id" | "tag" | "reason" | "notes">[]; paths: HighlightPath[] } {
  const lines = new Map<string, Pick<Line, "id" | "tag" | "reason" | "notes">>();
  const mark = (id: string, tag: TagKind, reason: string) => {
    // A part that two ways share keeps its first mark, unless the second says more.
    if (!lines.has(id) || tag === "reached") lines.set(id, { id, tag, reason, notes: [] });
  };
  if (answer.answer === "broken") {
    for (const way of answer.ways) {
      waySteps(graph, promise, answer, way).forEach(({ id, text }, index) => {
        const last = index === way.path.length - 1;
        const reason = text.replace(/\.$/, "");
        if (promise.kind !== "keeps_working")
          mark(id, index === 0 ? "start" : last ? "reached" : "onTheWay", reason);
        else if (last && answer.status === "unreachable" && way.path.length > 1)
          mark(id, "unreachable", reason);
        else mark(id, index === 0 && answer.lost?.type === "node" ? "off" : "stops", reason);
      });
    }
    return {
      lines: [...lines.values()],
      paths: answer.ways.map(({ path }) => ({ path, tone: "bad" })),
    };
  }
  if (answer.answer === "cannot_tell") {
    const gaps = gapsOf(graph, promise, answer);
    for (const gap of gaps) mark(gap.part, "cannotTell", gap.text.replace(/\.$/, ""));
    const paths: HighlightPath[] = answer.missing.flatMap(({ link_id }) => {
      const link = graph.connections.find((connection) => connection.id === link_id);
      return link ? [{ path: [link.source, link.target], tone: "info" as const }] : [];
    });
    for (const { path } of paths)
      if (path[1] && !lines.has(path[1]))
        mark(path[1], "cannotTell", "The meaning of a link to it is not known");
    return { lines: [...lines.values()], paths };
  }
  return { lines: [], paths: [] };
}

const words = { holds: "holds", broken: "broke", cannot_tell: "cannot be told any more" } as const;

/** What changed between two sets of answers, as one sentence, or an empty text. */
export function changedAnswers(
  before: Map<string, Verdict>,
  after: Map<string, Verdict>,
  where: string,
) {
  const counts = { broken: 0, cannot_tell: 0, holds: 0 };
  for (const [id, { answer }] of after) {
    const earlier = before.get(id)?.answer;
    if (!earlier || earlier === "no_answer" || answer === "no_answer" || earlier === answer)
      continue;
    counts[answer] += 1;
  }
  const parts = (["broken", "cannot_tell", "holds"] as const)
    .filter((answer) => counts[answer])
    .map((answer) => {
      const count = counts[answer];
      const verb = answer === "holds" ? plural(count, "now holds", "now hold") : words[answer];
      return `${count} ${plural(count, "promise", "promises")} ${verb}`;
    });
  return parts.length ? `${parts.join(", and ")} ${where}.` : "";
}

const isIds = (value: unknown) =>
  Array.isArray(value) &&
  value.length > 0 &&
  value.length <= maxPromiseParts &&
  new Set(value).size === value.length &&
  value.every(isId);

/** Promises as a saved design may hold them. A part may be gone; the person is told. */
export function isPromises(value: unknown): value is PromiseItem[] {
  return (
    Array.isArray(value) &&
    value.length <= maxPromises &&
    value.every((item) => {
      if (!isRecord(item) || !isId(item.id)) return false;
      if (!kinds.includes(item.kind as PromiseKind)) return false;
      const blanks = blanksOf(item.kind as PromiseKind);
      if (Object.keys(item).some((key) => !["id", "kind", ...blanks].includes(key))) return false;
      return blanks.every((blank) => {
        const fill = item[blank];
        if (blank !== "loss")
          return (
            isIds(fill) ||
            (canMark(item.kind as PromiseKind, blank) &&
              isRecord(fill) &&
              Object.keys(fill).length === 1 &&
              isMarkName(fill.mark))
          );
        const loss = item.loss;
        if (!isRecord(loss)) return false;
        if (Object.keys(loss).some((key) => !["type", "value", "region"].includes(key)))
          return false;
        if (loss.type === "any_zone") return loss.value === undefined && loss.region === undefined;
        return (
          ["node", "zone", "region"].includes(loss.type as string) &&
          isId(loss.value) &&
          (loss.region === undefined || (loss.type === "zone" && isId(loss.region)))
        );
      });
    }) &&
    new Set(value.map((item) => item.id)).size === value.length
  );
}

const checkPath = "/api/promises/check";

async function ask(graph: GraphData, promises: PromiseItem[], signal: AbortSignal) {
  const response = await fetch(checkPath, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph, promises }),
    signal,
  });
  const data: unknown = await response.json();
  const detail = isRecord(data) && typeof data.detail === "string" ? data.detail : "";
  if (response.status === 422 && detail) return { refused: detail };
  if (!response.ok || !isRecord(data) || !Array.isArray(data.answers))
    throw new Error(detail || "The promises could not be checked.");
  return { answers: data.answers as PromiseAnswer[] };
}

/**
 * Checks all promises on a design. One promise that cannot be asked, such as the loss of a zone
 * that is gone, does not hide the answers of the others.
 */
export async function checkPromises(
  graph: GraphData,
  promises: PromiseItem[],
  signal: AbortSignal,
): Promise<Map<string, Verdict>> {
  const verdicts = new Map<string, Verdict>();
  const askable = promises.filter((promise) => !goneParts(promise, graph).length);
  for (const promise of promises)
    if (!askable.includes(promise))
      verdicts.set(promise.id, {
        id: promise.id,
        answer: "no_answer",
        reason: "A part of this promise is not in the design that is shown.",
      });
  if (!askable.length) return verdicts;
  const refuse = (promise: PromiseItem, reason: string) =>
    verdicts.set(promise.id, { id: promise.id, answer: "no_answer", reason });
  const noPlace = "This design does not have the zone or region of this promise.";
  const together = await ask(graph, askable, signal);
  if (together.answers) for (const answer of together.answers) verdicts.set(answer.id, answer);
  else
    await Promise.all(
      askable.map(async (promise) => {
        const alone = askable.length > 1 ? await ask(graph, [promise], signal) : together;
        const answer = alone.answers?.[0];
        if (answer) verdicts.set(promise.id, answer);
        else
          refuse(
            promise,
            /does not match any node|no zone to lose/.test(alone.refused ?? "")
              ? noPlace
              : (alone.refused ?? noPlace),
          );
      }),
    );
  return verdicts;
}
