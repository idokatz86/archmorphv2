import {
  Check,
  CircleHelp,
  CircleX,
  Gauge,
  Lock,
  type LucideIcon,
  Play,
  Power,
  Route,
  Settings,
  ShieldAlert,
  Target,
  TriangleAlert,
  Unlink,
} from "lucide-react";
import { type GraphData, isMarkName, type MarkName } from "./graph";

export type Question = "failure" | "compromise" | "traffic";
export type FailureType = "node" | "zone" | "region";

export type FailureData = {
  affected: { node_id: string; status: "failed" | "degraded" | "unreachable"; path: string[] }[];
  unknown: string[];
  total?: number;
  affected_count: number;
  unaffected_count: number;
};
export type Reach = {
  node_id: string;
  path: string[];
  steps: number;
  sensitivity: string;
  crosses_tool_gateway: boolean;
  crosses_approval_step: boolean;
  /** The marks of the part, left out when it has none. */
  marks?: string[];
};
export type CompromiseData = { reachable: Reach[]; possible: string[]; limits: string[] };
export type TrafficEffect = {
  node_id: string;
  path: string[];
  status: string;
  note: string;
  scaling_mode: string;
  buffer_warning: string | null;
  possible_receivers: { node_id: string; depends_on: string }[];
};
export type TrafficData = {
  affected: TrafficEffect[];
  possible: string[];
  assumption: string;
  multiplier: number;
};

export type Answer =
  | { kind: "failure"; data: FailureData; failure: { type: FailureType; value: string } }
  | { kind: "compromise"; data: CompromiseData; start: string }
  | { kind: "traffic"; data: TrafficData; start: string };

export type Tone = "bad" | "warn" | "good" | "info";
export type TagKind =
  | "off"
  | "stops"
  | "unreachable"
  | "weakened"
  | "unknownLocation"
  | "cannotTell"
  | "takenOver"
  | "sensitive"
  | "reachable"
  | "unknownType"
  | "bottleneck"
  | "setting"
  | "cope"
  | "start"
  | "onTheWay"
  | "reached";

export const tagInfo: Record<TagKind, { label: string; tone: Tone }> = {
  off: { label: "Off", tone: "bad" },
  stops: { label: "Stops", tone: "bad" },
  unreachable: { label: "Cannot be reached", tone: "bad" },
  weakened: { label: "Weakened", tone: "warn" },
  unknownLocation: { label: "Unknown location", tone: "info" },
  cannotTell: { label: "Cannot tell", tone: "info" },
  takenOver: { label: "Taken over", tone: "bad" },
  sensitive: { label: "Sensitive", tone: "bad" },
  reachable: { label: "Reachable", tone: "warn" },
  unknownType: { label: "Unknown", tone: "info" },
  bottleneck: { label: "Will not keep up", tone: "bad" },
  setting: { label: "Needs a setting", tone: "warn" },
  cope: { label: "Should cope", tone: "good" },
  start: { label: "Starts here", tone: "warn" },
  onTheWay: { label: "On the way", tone: "warn" },
  reached: { label: "Reached", tone: "bad" },
};

export const tagIcons: Record<TagKind, LucideIcon> = {
  off: Power,
  stops: CircleX,
  unreachable: Unlink,
  weakened: TriangleAlert,
  unknownLocation: CircleHelp,
  cannotTell: CircleHelp,
  takenOver: ShieldAlert,
  sensitive: Lock,
  reachable: Route,
  unknownType: CircleHelp,
  bottleneck: Gauge,
  setting: Settings,
  cope: Check,
  start: Play,
  onTheWay: Route,
  reached: Target,
};

export const toneIcons: Record<Tone, LucideIcon> = {
  bad: CircleX,
  warn: TriangleAlert,
  good: Check,
  info: CircleHelp,
};

export type Line = {
  id: string;
  /** Set when one part has more than one line. */
  key?: string;
  name: string;
  reason: string;
  notes: string[];
  /** The vendor pages behind the notes. */
  sources?: string[];
  tag?: TagKind;
  path: string[];
  /** The marks of the part, in the attack test. */
  marks?: MarkName[];
};
export type Group = { title: string; lines: Line[] };
export type Summary = {
  title: string;
  sentence: string;
  bar?: ("stops" | "unreachable" | "weakened" | "unknown" | "fine")[];
  groups: Group[];
  receivers: { id: string; name: string; reason: string; notes: string[] }[];
  limits: string[];
};

export function readableName(name: string) {
  return name.replaceAll("_", " ").replace(/^./, (letter) => letter.toLocaleUpperCase());
}

export function namer(graph: GraphData | null) {
  const names = new Map(graph?.nodes.map((node) => [node.id, readableName(node.name)]));
  return (id: string) => names.get(id) ?? id;
}

export function plural(count: number, one: string, many: string) {
  return count === 1 ? one : many;
}

const inferredNote = "Based on something that was inferred, not read. Check it.";
const inferredPartNote = "Inferred, not read. Check it.";
const inferredKindNote = "We worked this out from a reference in the file.";

// True when a part or a connection along the path was inferred rather than read.
function inferred(graph: GraphData, path: string[]) {
  const nodes = new Map(graph.nodes.map((node) => [node.id, node]));
  if (path.some((id) => nodes.get(id)?.evidence.status === "inferred")) return true;
  return path.slice(1).some((id, index) => {
    const previous = path[index];
    return graph.connections.some(
      (connection) =>
        connection.evidence.status === "inferred" &&
        ((connection.source === id && connection.target === previous) ||
          (connection.source === previous && connection.target === id)),
    );
  });
}

// True when a need along the path was worked out from a line in a file, not read from a rule.
// Attack and traffic follow a need forwards. A failure follows it backwards.
function inferredKind(graph: GraphData, path: string[], direction: "forwards" | "backwards") {
  return path.slice(1).some((id, index) => {
    const previous = path[index];
    const [source, target] = direction === "forwards" ? [previous, id] : [id, previous];
    return graph.connections.some(
      (connection) =>
        connection.source === source &&
        connection.target === target &&
        connection.kind !== undefined &&
        connection.kind_status === "inferred" &&
        /\.tf:\d+$/.test(connection.evidence.source),
    );
  });
}

const unexplainedLinkReason = "The design does not say why it is linked";

function cannotTell(count: number) {
  return ` We cannot tell for ${count} more ${plural(count, "part", "parts")}.`;
}

// Parts reached only through a link of unknown meaning, listed apart from the certain results.
function cannotTellGroup(name: (id: string) => string, ids: string[], outcome: string): Group {
  const lines: Line[] = ids.map((id) => ({
    id,
    name: name(id),
    reason: `${unexplainedLinkReason}, so ${outcome}`,
    notes: [],
    tag: "cannotTell",
    path: [id],
  }));
  return { title: "We cannot tell", lines: lines.sort(byDistance) };
}

function byDistance(a: Line, b: Line) {
  return a.path.length - b.path.length || a.name.localeCompare(b.name);
}

function chain(names: string[], first: string, then: string) {
  return names.map((name, index) => `${index ? then : first} ${name}`).join(", ");
}

export function failureSummary(
  graph: GraphData,
  failure: { type: FailureType; value: string },
  data: FailureData,
): Summary {
  const name = namer(graph);
  const total = data.total ?? graph.nodes.length;
  const affectedIds = new Set(data.affected.map((effect) => effect.node_id));
  const unknownIds = new Set(data.unknown);
  const unknown = data.unknown.filter((id) => !affectedIds.has(id));
  const location = failure.type === "zone" ? "zones are" : "region is";
  const places = new Map(graph.nodes.map((node) => [node.id, node]));
  // A part can also be unknown because of a link that nobody can explain.
  const noLocation = (id: string) => {
    const node = places.get(id);
    return failure.type === "zone"
      ? !node?.zones?.length
      : failure.type === "region" && !node?.region;
  };
  const stops: Line[] = [];
  const unreachable: Line[] = [];
  const weakened: Line[] = [];
  for (const effect of data.affected) {
    const root = effect.path.length === 1;
    let reason: string;
    if (!root && effect.status === "unreachable") {
      reason = chain(
        effect.path.slice(0, -1).reverse().map(name),
        "Reached through",
        "which is reached through",
      );
    } else if (!root) {
      reason = chain(effect.path.slice(0, -1).reverse().map(name), "Needs", "which needs");
    } else if (failure.type === "node") {
      reason = "You switched this off";
    } else if (failure.type === "region") {
      reason = `It runs in region ${failure.value}`;
    } else if (effect.status === "failed") {
      reason = `It runs only in zone ${failure.value}`;
    } else {
      reason = `It runs in zone ${failure.value} and in other zones`;
    }
    const notes = inferred(graph, effect.path) ? [inferredNote] : [];
    if (inferredKind(graph, effect.path, "backwards")) notes.push(inferredKindNote);
    if (effect.status !== "failed" && unknownIds.has(effect.node_id)) {
      notes.push(`Its ${location} not recorded, so it might stop too`);
    }
    const line: Line = {
      id: effect.node_id,
      name: name(effect.node_id),
      reason,
      notes,
      tag:
        effect.status === "degraded"
          ? "weakened"
          : effect.status === "unreachable"
            ? "unreachable"
            : root && failure.type === "node"
              ? "off"
              : "stops",
      path: effect.path,
    };
    (effect.status === "failed"
      ? stops
      : effect.status === "unreachable"
        ? unreachable
        : weakened
    ).push(line);
  }
  const unexplainedLink = (id: string) =>
    graph.connections.some((link) => link.source === id && link.kind === "unknown");
  const unknownLines: Line[] = unknown.map((id) => ({
    id,
    name: name(id),
    reason: noLocation(id)
      ? `Its ${location} not recorded, so it might stop too`
      : unexplainedLink(id)
        ? `${unexplainedLinkReason}, so it might stop too`
        : "The design does not tell us enough, so it might stop too",
    notes: [],
    tag: noLocation(id) ? "unknownLocation" : "cannotTell",
    path: [id],
  }));
  stops.sort(byDistance);
  unreachable.sort(byDistance);
  weakened.sort(byDistance);
  unknownLines.sort(byDistance);

  const subject =
    failure.type === "node"
      ? name(failure.value)
      : failure.type === "zone"
        ? `zone ${failure.value}`
        : `region ${failure.value}`;
  const f = stops.length;
  const r = unreachable.length;
  const d = weakened.length;
  const u = unknownLines.length;
  const onlyLocations = unknown.every(noLocation);
  let sentence = `If ${subject} goes down, `;
  if (!f && !r && !d && !u) {
    sentence += "no part stops.";
  } else {
    sentence += `${f} of ${total} ${plural(total, "part", "parts")} ${plural(f, "stops", "stop")}`;
    if (r && d) sentence += `, ${r} cannot be reached`;
    else if (r) sentence += ` and ${r} cannot be reached`;
    if (d) sentence += `, and ${d} ${plural(d, "is", "are")} weakened`;
    sentence += ".";
    if (u) {
      sentence += onlyLocations
        ? ` ${u} more ${plural(u, "part has", "parts have")} an unknown location, so ${plural(u, "it", "they")} might stop too.`
        : cannotTell(u);
    }
  }
  const bar: NonNullable<Summary["bar"]> = [
    ...stops.map(() => "stops" as const),
    ...unreachable.map(() => "unreachable" as const),
    ...weakened.map(() => "weakened" as const),
    ...unknownLines.map(() => "unknown" as const),
  ];
  while (bar.length < total) bar.push("fine");

  return {
    title: "Failure test",
    sentence,
    bar,
    groups: [
      { title: "Stops", lines: stops },
      { title: "Cannot be reached", lines: unreachable },
      { title: "Weakened", lines: weakened },
      { title: onlyLocations ? "Unknown location" : "We cannot tell", lines: unknownLines },
    ].filter((group) => group.lines.length),
    receivers: [],
    limits: [
      "Backups, copies and retries are not in the design, so this assumes there are none.",
      ...(u
        ? [
            onlyLocations
              ? "Parts with an unknown location are listed separately. They might or might not stop."
              : "Parts that we cannot judge are listed separately. They might or might not stop.",
          ]
        : []),
      ...([...stops, ...unreachable, ...weakened].some((line) => line.notes.length)
        ? ["Some lines rely on parts or connections that were inferred, not read. They say so."]
        : []),
    ],
  };
}

const sensitivityOrder: Record<string, number> = { sensitive: 0, unknown: 1, not_sensitive: 2 };

export function compromiseSummary(graph: GraphData, start: string, data: CompromiseData): Summary {
  const name = namer(graph);
  const root = data.reachable.find((entry) => entry.steps === 0);
  const startId = root?.node_id ?? start;
  const others = data.reachable
    .filter((entry) => entry.node_id !== startId)
    .sort(
      (a, b) =>
        (sensitivityOrder[a.sensitivity] ?? 3) - (sensitivityOrder[b.sensitivity] ?? 3) ||
        a.steps - b.steps ||
        name(a.node_id).localeCompare(name(b.node_id)),
    );
  const line = (entry: Reach): Line => {
    const notes: string[] = [];
    if (entry.steps === 0 && entry.sensitivity === "sensitive")
      notes.push("Holds something sensitive");
    if (entry.sensitivity === "unknown") {
      notes.push("Its type is unknown, so it might hold something sensitive");
    }
    if (entry.crosses_tool_gateway) notes.push("The way there passes a tool gateway");
    if (entry.crosses_approval_step) notes.push("The way there passes a human approval step");
    if (inferred(graph, entry.path)) notes.push(inferredNote);
    if (inferredKind(graph, entry.path, "forwards")) notes.push(inferredKindNote);
    const middle = entry.path.slice(1, -1).map(name);
    return {
      id: entry.node_id,
      name: name(entry.node_id),
      reason:
        entry.steps === 0
          ? "The attacker starts here"
          : middle.length
            ? `Reached from ${name(startId)} through ${middle.join(", then ")}`
            : `Reached directly from ${name(startId)}`,
      notes,
      tag:
        entry.steps === 0
          ? "takenOver"
          : entry.sensitivity === "sensitive"
            ? "sensitive"
            : entry.sensitivity === "unknown"
              ? "unknownType"
              : "reachable",
      path: entry.path,
      // Names this screen does not know are left out rather than shown as they came.
      ...(entry.marks?.some(isMarkName) ? { marks: entry.marks.filter(isMarkName) } : {}),
    };
  };
  const n = others.length;
  const k = others.filter((entry) => entry.sensitivity === "sensitive").length;
  const u = others.filter((entry) => entry.sensitivity === "unknown").length;
  let sentence = `If ${name(startId)} is taken over, an attacker could reach `;
  if (!n) {
    sentence += "no other part.";
  } else {
    sentence += `${n} other ${plural(n, "part", "parts")}, and ${k} of them ${plural(k, "holds", "hold")} something sensitive.`;
    if (u) {
      sentence += ` ${u} ${plural(u, "is", "are")} of unknown type, so ${plural(u, "it", "they")} might too.`;
    }
  }
  if (data.possible.length) sentence += cannotTell(data.possible.length);
  const group = (title: string, entries: Reach[]) => ({ title, lines: entries.map(line) });
  return {
    title: "Attack test",
    sentence,
    groups: [
      group("Taken over", root ? [root] : []),
      group(
        "Holds something sensitive",
        others.filter((entry) => entry.sensitivity === "sensitive"),
      ),
      group(
        "Unknown type",
        others.filter((entry) => entry.sensitivity === "unknown"),
      ),
      group(
        "Nothing sensitive found",
        others.filter((entry) => !["sensitive", "unknown"].includes(entry.sensitivity)),
      ),
      cannotTellGroup(name, data.possible, "an attacker might reach it too"),
    ].filter((item) => item.lines.length),
    receivers: [],
    limits: data.limits,
  };
}

const trafficGroups: { status: string; title: string; tag?: TagKind }[] = [
  { status: "likely_bottleneck", title: "Will not keep up", tag: "bottleneck" },
  { status: "needs_configuration", title: "Needs a setting", tag: "setting" },
  { status: "check_limits", title: "Should cope within its limits", tag: "cope" },
  { status: "unknown", title: "Unknown", tag: "unknownType" },
  { status: "not_affected", title: "Not affected by traffic" },
];

export function times(multiplier: number) {
  return `${multiplier.toLocaleString("en")} times`;
}

export function trafficSummary(graph: GraphData, start: string, data: TrafficData): Summary {
  const name = namer(graph);
  const startId = data.affected.find((effect) => effect.path.length === 1)?.node_id ?? start;
  const lines = new Map<string, Line[]>();
  for (const effect of data.affected) {
    const group = trafficGroups.find((item) => item.status === effect.status);
    const notes = [effect.note, effect.buffer_warning ?? ""].filter(Boolean);
    if (inferred(graph, effect.path)) notes.push(inferredNote);
    if (inferredKind(graph, effect.path, "forwards")) notes.push(inferredKindNote);
    const line: Line = {
      id: effect.node_id,
      name: name(effect.node_id),
      reason:
        effect.path.length === 1
          ? "Traffic starts here"
          : chain(
              effect.path.slice(0, -1).reverse().map(name),
              "Gets traffic from",
              "which gets it from",
            ),
      notes,
      tag: group ? group.tag : "unknownType",
      path: effect.path,
    };
    const status = group?.status ?? "unknown";
    lines.set(status, [...(lines.get(status) ?? []), line]);
  }
  for (const group of lines.values()) group.sort(byDistance);
  const bottlenecks = lines.get("likely_bottleneck") ?? [];
  const settings = lines.get("needs_configuration")?.length ?? 0;
  const unknown = lines.get("unknown")?.length ?? 0;
  const cope = lines.get("check_limits")?.length ?? 0;
  const head = `If traffic to ${name(startId)} grows ${times(data.multiplier)}`;
  let sentence: string;
  if (bottlenecks[0]) {
    sentence = `${head}, ${bottlenecks[0].name} is the first likely bottleneck.`;
    if (bottlenecks.length > 1) {
      sentence += ` ${bottlenecks.length} parts will not keep up in all.`;
    }
  } else if (settings) {
    sentence = `${head}, no part is a likely bottleneck, but ${settings} ${plural(settings, "needs a setting", "need a setting")} to keep up.`;
  } else if (unknown) {
    sentence = `${head}, no known part is a bottleneck.`;
  } else if (cope) {
    sentence = `${head}, ${cope} ${plural(cope, "part", "parts")} should cope within ${plural(cope, "its", "their")} limits.`;
  } else {
    sentence = `${head}, no part it reaches needs to scale.`;
  }
  if (unknown) {
    sentence += ` ${unknown} ${plural(unknown, "part is", "parts are")} of unknown type and ${plural(unknown, "was", "were")} not checked.`;
  }
  if (data.possible.length) sentence += cannotTell(data.possible.length);
  const receivers = new Map<string, Summary["receivers"][number]>();
  for (const effect of data.affected) {
    for (const receiver of effect.possible_receivers) {
      if (!receivers.has(receiver.node_id)) {
        receivers.set(receiver.node_id, {
          id: receiver.node_id,
          name: name(receiver.node_id),
          reason: `Needs ${name(receiver.depends_on)}`,
          notes:
            inferredKind(graph, effect.path, "forwards") ||
            inferredKind(graph, [receiver.depends_on, receiver.node_id], "backwards")
              ? [inferredKindNote]
              : [],
        });
      }
    }
  }
  return {
    title: "Traffic test",
    sentence,
    groups: [
      ...trafficGroups.map((group) => ({
        title: group.title,
        lines: lines.get(group.status) ?? [],
      })),
      cannotTellGroup(name, data.possible, "it might get this traffic too"),
    ].filter((group) => group.lines.length),
    receivers: [...receivers.values()].sort((a, b) => a.name.localeCompare(b.name)),
    limits: [data.assumption],
  };
}

export function summarize(graph: GraphData, answer: Answer): Summary {
  if (answer.kind === "failure") return failureSummary(graph, answer.failure, answer.data);
  if (answer.kind === "compromise") return compromiseSummary(graph, answer.start, answer.data);
  return trafficSummary(graph, answer.start, answer.data);
}

export type MorphEntry = {
  node_id: string;
  original_kind: string;
  new_kind: string;
  verdict: string;
  differences: string[];
  location_required: boolean;
  goes_with?: string | null;
  sources?: string[];
  settings_to_set?: string[];
};

/** Plain words for each setting a part can carry. */
export const settingWords: Record<string, string> = {
  inbound_rule: "firewall rules",
  public_access: "public access",
  encryption: "encryption",
  deletion_protection: "deletion protection",
  backup_retention_days: "backup retention",
  multi_zone: "multiple zones",
  engine: "engine",
  engine_version: "engine version",
  size: "size",
  copies: "number of copies",
};

export const cloudNames: Record<string, string> = {
  aws: "AWS",
  azure: "Azure",
  gcp: "Google Cloud",
  other: "another provider",
};

export type ChangeSummary = { sentence: string; groups: Group[]; notes: string[] };

/** The cloud that a version was moved to. Older saved designs do not say it. */
export function movedTo(
  variant: { graph: GraphData; report?: { entries: MorphEntry[] }; cloud?: string },
  fallback: string,
): string {
  const moved = variant.report?.entries.find(
    (entry) => entry.verdict === "equivalent" || entry.verdict === "works_with_changes",
  );
  const provider = variant.graph.nodes.find((node) => node.id === moved?.node_id)?.provider;
  return variant.cloud ?? provider ?? fallback;
}

export function changeSummary(
  variant: {
    graph: GraphData;
    report?: { entries: MorphEntry[] };
    added?: { node_id: string }[];
    covered?: { part: string; name: string; node_id: string; reason: string }[];
    cloud?: string;
  },
  fallbackCloud: string,
): ChangeSummary {
  const name = namer(variant.graph);
  const nodes = new Map(variant.graph.nodes.map((node) => [node.id, node]));
  const inferredPart = (id: string) => nodes.get(id)?.evidence.status === "inferred";
  if (variant.report) {
    const entries = variant.report.entries;
    const moved = entries.filter(
      (entry) => entry.verdict === "equivalent" || entry.verdict === "works_with_changes",
    );
    const target = movedTo(variant, fallbackCloud);
    const cloud = cloudNames[target] ?? target;
    const line = (entry: MorphEntry, reason: string, notes: string[] = []): Line => {
      const settings = moved.includes(entry) ? (entry.settings_to_set ?? []) : [];
      const all = settings.length
        ? [
            ...notes,
            `Set again in ${cloud}: ${settings.map((setting) => settingWords[setting] ?? setting.replaceAll("_", " ")).join(", ")}`,
          ]
        : notes;
      return {
        id: entry.node_id,
        name: name(entry.node_id),
        reason,
        notes: inferredPart(entry.node_id) ? [...all, inferredPartNote] : all,
        ...(entry.sources?.length ? { sources: entry.sources } : {}),
        path: [entry.node_id],
      };
    };
    const helpers = entries.filter((entry) => entry.verdict === "unsupported" && entry.goes_with);
    const unsupported = entries.filter(
      (entry) => entry.verdict === "unsupported" && !entry.goes_with,
    );
    const total = entries.length;
    const u = unsupported.length;
    const there = entries.filter((entry) => entry.verdict === "unchanged").length;
    let sentence = `${moved.length} of ${total} ${plural(total, "part moves", "parts move")} to ${cloud}.`;
    if (u) sentence += ` ${u} ${plural(u, "has", "have")} no match.`;
    if (helpers.length)
      sentence += ` ${helpers.length} ${plural(helpers.length, "goes", "go")} with another part.`;
    if (there) sentence += ` ${there} ${plural(there, "is", "are")} already there.`;
    const sorted = (list: MorphEntry[]) =>
      [...list].sort((a, b) => name(a.node_id).localeCompare(name(b.node_id)));
    return {
      sentence,
      groups: [
        {
          title: "No match",
          lines: sorted(unsupported).map((entry) =>
            line(
              entry,
              `No matching service was found in ${cloud}. It stays as it is until you decide.`,
              entry.differences,
            ),
          ),
        },
        {
          title: "Needs changes",
          lines: sorted(entries.filter((entry) => entry.verdict === "works_with_changes")).map(
            (entry) => line(entry, "Works, with these differences:", entry.differences),
          ),
        },
        {
          title: "Goes with another part",
          lines: sorted(helpers).map((entry) => line(entry, entry.goes_with ?? "")),
        },
        {
          title: "Stays the same",
          lines: sorted(
            entries.filter(
              (entry) => entry.verdict === "equivalent" || entry.verdict === "unchanged",
            ),
          ).map((entry) =>
            entry.verdict === "equivalent"
              ? line(entry, `Works the same way in ${cloud}`, entry.differences)
              : line(entry, "Nothing changes"),
          ),
        },
      ].filter((group) => group.lines.length),
      notes: entries.some((entry) => entry.location_required)
        ? ["Parts that move have no location yet. Choose one before you build."]
        : [],
    };
  }
  if (!variant.added) {
    const total = variant.graph.nodes.length;
    return {
      sentence: `The new version has ${total} ${plural(total, "part", "parts")}. No details about the change were returned.`,
      groups: [],
      notes: [],
    };
  }
  const added = variant.added;
  const covered = variant.covered ?? [];
  const n = added.length;
  return {
    sentence: n
      ? `${n} ${plural(n, "part is", "parts are")} added to make it ready for AI agents.`
      : "No parts were added. It already has what AI agents need.",
    groups: [
      {
        title: "Added",
        lines: added.map((part) => ({
          id: part.node_id,
          name: name(part.node_id),
          reason: nodes.get(part.node_id)?.evidence.source ?? "",
          notes: inferredPart(part.node_id) ? [inferredPartNote] : [],
          path: [part.node_id],
        })),
      },
      {
        title: "Covered without a new part",
        lines: covered.map((item) => ({
          id: item.node_id,
          key: item.part,
          name: item.name,
          reason: `Done by ${name(item.node_id)}. ${item.reason}`,
          notes: [],
          path: [item.node_id],
        })),
      },
    ].filter((group) => group.lines.length),
    notes: [],
  };
}
