import {
  Archive,
  Ban,
  Box,
  Building2,
  CircleHelp,
  Database,
  DoorOpen,
  GitFork,
  Globe,
  Inbox,
  Link2,
  Lock,
  type LucideIcon,
  MessageSquare,
  Network,
  PencilLine,
  Plus,
  Server,
  Shield,
  TriangleAlert,
  Users,
  Zap,
} from "lucide-react";
import { useState } from "react";
import type { TagKind, Tone } from "./answers";

export type EvidenceStatus = "observed" | "inferred" | "stated" | "proposed";
export type Provider = "aws" | "azure" | "gcp" | "other";

export type Evidence = {
  source: string;
  status: EvidenceStatus;
};

export const settingNames = [
  "inbound_rule",
  "public_access",
  "encryption",
  "deletion_protection",
  "backup_retention_days",
  "multi_zone",
  "engine",
  "engine_version",
  "size",
  "copies",
] as const;
export type SettingName = (typeof settingNames)[number];

/** A setting read for a part. `value: null` means not known. */
export type Setting = {
  name: SettingName;
  value: boolean | number | string | null;
  ports?: string | null;
  source: string;
};

export type GraphNode = {
  id: string;
  name: string;
  kind: string;
  provider: Provider;
  region: string | null;
  zones?: string[];
  /** The group in which people look for the part. */
  area?: string | null;
  settings?: Setting[];
  /** Left out when the part has no marks. No mark does not mean that it is not sensitive. */
  marks?: Mark[];
  evidence: Evidence;
};

export const markNames = ["sensitive", "open_to_outsiders", "way_out"] as const;
export type MarkName = (typeof markNames)[number];
/** Something that the part is, such as sensitive, with where this comes from. */
export type Mark = { name: MarkName; evidence: Evidence };
export const markWords: Record<MarkName, string> = {
  sensitive: "Sensitive",
  open_to_outsiders: "Open to outsiders",
  way_out: "Way out",
};
export const markIcons: Record<MarkName, LucideIcon> = {
  sensitive: Lock,
  open_to_outsiders: Globe,
  way_out: DoorOpen,
};
export const isMarkName = (value: unknown): value is MarkName =>
  markNames.includes(value as MarkName);

// The longest word last, so that on a narrow card the two short ones share the first line.
const cardOrder: Record<MarkName, number> = { sensitive: 0, way_out: 1, open_to_outsiders: 2 };

/** The marks of a part as words and icons, each said in text. */
export function PartMarks({ marks, className }: { marks?: Mark[]; className?: string }) {
  if (!marks?.length) return null;
  return (
    <ul className={`part-marks${className ? ` ${className}` : ""}`} aria-label="Marks">
      {[...marks]
        .sort((a, b) => cardOrder[a.name] - cardOrder[b.name])
        .map(({ name, evidence }) => {
          const Icon = markIcons[name];
          return (
            <li key={name} className={`part-mark evidence-${evidence.status}`}>
              <Icon size={12} aria-hidden="true" focusable="false" />
              {markWords[name]}
            </li>
          );
        })}
    </ul>
  );
}

export type ConnectionKind = "needs" | "sends_to" | "placed_in" | "unknown";
const connectionKinds: ConnectionKind[] = ["needs", "sends_to", "placed_in", "unknown"];

export type GraphConnection = {
  id: string;
  source: string;
  target: string;
  kind?: ConnectionKind;
  kind_status?: EvidenceStatus;
  /** What the source may do to the target, read from its permissions. Left out when unknown. */
  rights?: Right[];
  evidence: Evidence;
};

export type RightName = "read" | "write" | "send";
const rightNames: RightName[] = ["read", "write", "send"];
export type Right = { name: RightName; evidence: Evidence };

export type GraphData = {
  nodes: GraphNode[];
  connections: GraphConnection[];
};

export type NodeAnnotation = {
  verdict?: string;
  differences?: string[];
  originalKind?: string;
  newKind?: string;
  locationRequired?: boolean;
  tag?: TagKind;
  reason?: string;
  notes?: string[];
  /** The part as it was read, when the person corrected it. */
  reading?: GraphNode;
};

export const evidenceWords: Record<EvidenceStatus, string> = {
  observed: "Read from your input.",
  inferred: "Inferred, not read. Check it.",
  stated: "Stated by you.",
  proposed: "Proposed by Archmorph. It does not exist yet.",
};

export type HighlightPath = { path: string[]; tone: Tone };

export type CapabilityKind = "runs" | "data" | "messages" | "connects" | "protects" | "other";
export type GraphPanelMode = "details" | "list" | "search" | "none";

export const providers: Provider[] = ["aws", "azure", "gcp", "other"];
export const statuses: EvidenceStatus[] = ["observed", "inferred", "stated", "proposed"];

export const capabilityLabels: Record<CapabilityKind, string> = {
  runs: "Runs things",
  data: "Keeps data",
  messages: "Passes messages",
  connects: "Connects",
  protects: "Protects",
  other: "Other",
};

export const capabilityGroups: Record<string, CapabilityKind> = {
  virtual_machine: "runs",
  serverless_container: "runs",
  managed_kubernetes: "runs",
  function: "runs",
  object_storage: "data",
  block_storage: "data",
  file_storage: "data",
  postgresql_database: "data",
  key_value_database: "data",
  in_memory_cache: "data",
  log_store: "data",
  data_warehouse: "data",
  queue: "messages",
  publish_subscribe_topic: "messages",
  event_stream: "messages",
  load_balancer: "connects",
  cdn: "connects",
  virtual_network: "connects",
  subnet: "connects",
  nat_gateway: "connects",
  dns_zone: "connects",
  api_gateway: "connects",
  secret_store: "protects",
  network_firewall: "protects",
  workload_identity: "protects",
  encryption_key: "protects",
};

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export type CatalogMatch = {
  capability: CapabilityKind;
  capabilityName?: string;
  serviceName?: string;
  productIcon?: string;
  /** The cloud of the product. */
  provider?: Provider;
  /** What each cloud calls one of our own types. */
  ownNames?: Record<string, string>;
  /** The products of a database type that can run several engines. */
  engines?: DatabaseEngine[];
  /** The name of such a type when its engine is not in the catalog. */
  generalName?: string;
};

type DatabaseEngine = {
  id: string;
  written_as?: string[];
  products: Record<string, { name: string; terraform_type: string }>;
  moves_as?: string | null;
};
export type Catalog = Map<string, CatalogMatch>;

const outsideTheCloud = new Set(["archmorph_on_premises", "archmorph_external"]);

function providerOf(cloud: unknown): Provider | undefined {
  return providers.find((provider) => provider === cloud);
}

export function capabilityMap(value: unknown): Map<string, CatalogMatch> {
  const map = new Map<string, CatalogMatch>();
  if (!isRecord(value) || !Array.isArray(value.capabilities)) return map;

  for (const entry of value.capabilities) {
    if (!isRecord(entry) || typeof entry.name !== "string") continue;
    const category = capabilityGroups[entry.name] ?? "other";
    map.set(entry.name, { capability: category, capabilityName: entry.name });
    if (!isRecord(entry.services)) continue;
    for (const [cloud, service] of Object.entries(entry.services)) {
      if (!isRecord(service)) continue;
      const match = {
        capability: category,
        capabilityName: entry.name,
        serviceName: typeof service.name === "string" ? service.name : undefined,
        productIcon: `/icons/${cloud}/${entry.name}.svg`,
        provider: providerOf(cloud),
      };
      if (typeof service.terraform_type === "string") {
        map.set(service.terraform_type, match);
      }
      if (Array.isArray(service.other_types)) {
        for (const kind of service.other_types) {
          if (typeof kind === "string") {
            map.set(kind, match);
          }
        }
      }
    }
  }
  for (const own of Array.isArray(value.own_types) ? value.own_types : []) {
    if (!isRecord(own) || typeof own.terraform_type !== "string") continue;
    map.set(own.terraform_type, {
      capability: own.kind as CapabilityKind,
      capabilityName: own.terraform_type,
      serviceName: own.name as string,
      ...(isRecord(own.products) ? { ownNames: own.products as Record<string, string> } : {}),
      // An agent part belongs to the cloud of its design, so a correction keeps that cloud.
      provider: outsideTheCloud.has(own.terraform_type) ? "other" : undefined,
    });
  }
  const databases = isRecord(value.databases) ? value.databases : {};
  if (Array.isArray(databases.engines)) {
    for (const kind of ["aws_db_instance", "aws_rds_cluster", "google_sql_database_instance"]) {
      const match = map.get(kind);
      const names = isRecord(databases.products) ? databases.products : {};
      if (match)
        map.set(kind, {
          ...match,
          engines: databases.engines as DatabaseEngine[],
          generalName: names[match.provider ?? ""] as string | undefined,
        });
    }
  }
  for (const product of Array.isArray(value.products) ? value.products : []) {
    if (!isRecord(product) || !Array.isArray(product.terraform_types)) continue;
    for (const kind of product.terraform_types) {
      map.set(kind, {
        capability: product.kind as CapabilityKind,
        serviceName: product.name as string,
        productIcon: `/icons/${product.cloud}/${product.icon}.svg`,
        provider: providerOf(product.cloud),
      });
    }
  }
  return map;
}

// These types can only be one engine.
const engineOfType: Record<string, string> = {
  azurerm_postgresql_flexible_server: "postgres",
  azurerm_mysql_flexible_server: "mysql",
};

/** The database engine as it was read, or undefined when it is not known. */
export function writtenEngine(node: GraphNode): string | undefined {
  const value = (name: SettingName) => node.settings?.find((item) => item.name === name)?.value;
  const written =
    engineOfType[node.kind] ??
    value("engine") ??
    (node.kind.startsWith("google_") ? value("engine_version") : undefined);
  return typeof written === "string" ? written.toLowerCase() : undefined;
}

/**
 * The product of a part. A type such as `aws_db_instance` can run several databases, so its name
 * depends on the engine in the settings. `kind` asks what the part is called as another type.
 */
export function productOf(
  catalog: Catalog | undefined,
  node: GraphNode,
  kind = node.kind,
): CatalogMatch | undefined {
  const match = catalog?.get(kind);
  const ownName = match?.ownNames?.[node.provider];
  if (match && ownName) return { ...match, serviceName: ownName };
  const written = writtenEngine(node);
  if (!match?.engines || !written) return match;
  const find = (text: string) =>
    match.engines?.find((engine) =>
      [engine.id, ...(engine.written_as ?? [])].some((pattern) =>
        pattern.endsWith("*") ? text.startsWith(pattern.slice(0, -1)) : text === pattern,
      ),
    );
  const engine = find(written);
  const cloud = match.provider ?? "";
  const product = engine?.products[cloud] ?? find(engine?.moves_as ?? "")?.products[cloud];
  const general = match.generalName ?? match.serviceName;
  return { ...match, serviceName: product?.name ?? `${general} (${written.slice(0, 40)})` };
}

export const capabilityIcons: Record<CapabilityKind, LucideIcon> = {
  runs: Server,
  data: Database,
  messages: MessageSquare,
  connects: Network,
  protects: Shield,
  other: CircleHelp,
};

export const specificIcons: Record<string, LucideIcon> = {
  object_storage: Archive,
  block_storage: Archive,
  file_storage: Archive,
  postgresql_database: Database,
  key_value_database: Database,
  queue: Inbox,
  function: Zap,
  serverless_container: Box,
  load_balancer: GitFork,
  archmorph_on_premises: Building2,
  archmorph_external: Users,
};

/** A product's own icon at 24 pixels, or the neutral icon of a part without a product. */
export function PartIcon({ match }: { match?: CatalogMatch }) {
  const [brokenIcon, setBrokenIcon] = useState<string>();
  const productIcon = match?.productIcon === brokenIcon ? undefined : match?.productIcon;
  const Icon =
    specificIcons[match?.capabilityName ?? ""] ?? capabilityIcons[match?.capability ?? "other"];
  return productIcon ? (
    <img
      className="part-icon"
      src={productIcon}
      alt=""
      width={24}
      height={24}
      draggable={false}
      onError={() => setBrokenIcon(productIcon)}
    />
  ) : (
    <Icon className="part-icon" size={24} aria-hidden="true" focusable="false" />
  );
}

/** The icon of a part with the name of its product beside it. */
export function PartProduct({ node, catalog }: { node?: GraphNode; catalog?: Catalog }) {
  if (!node) return null;
  const match = productOf(catalog, node);
  return (
    <span className="part-product">
      <PartIcon match={match} />
      <span>{match?.serviceName ?? "Unknown type"}</span>
    </span>
  );
}

export const verdictBadges: Record<
  string,
  { label: string; tone: "warn" | "danger" | "accent"; icon: LucideIcon }
> = {
  "works with changes": { label: "Check", tone: "warn", icon: TriangleAlert },
  unsupported: { label: "No match", tone: "danger", icon: Ban },
  added: { label: "Added", tone: "accent", icon: Plus },
  changed: { label: "Changed", tone: "accent", icon: PencilLine },
  "goes along": { label: "Goes along", tone: "accent", icon: Link2 },
};

function hasOnlyKeys(value: Record<string, unknown>, keys: string[]) {
  return Object.keys(value).every((key) => keys.includes(key));
}

function isEvidence(value: unknown): value is Evidence {
  return (
    isRecord(value) &&
    hasOnlyKeys(value, ["source", "status"]) &&
    typeof value.source === "string" &&
    value.source.trim().length > 0 &&
    statuses.includes(value.status as EvidenceStatus)
  );
}

/** Marks as the server allows them: known names, each once. */
function isMarks(value: unknown): value is Mark[] {
  if (value === undefined) return true;
  if (
    !Array.isArray(value) ||
    !value.every(
      (mark) =>
        isRecord(mark) &&
        hasOnlyKeys(mark, ["name", "evidence"]) &&
        isMarkName(mark.name) &&
        isEvidence(mark.evidence),
    )
  )
    return false;
  return new Set(value.map((mark) => mark.name)).size === value.length;
}

/** Rights as the server allows them: at least one, known names, each once. */
function isRights(value: unknown): value is Right[] {
  if (value === undefined) return true;
  if (
    !Array.isArray(value) ||
    value.length === 0 ||
    !value.every(
      (right) =>
        isRecord(right) &&
        hasOnlyKeys(right, ["name", "evidence"]) &&
        rightNames.includes(right.name as RightName) &&
        isEvidence(right.evidence),
    )
  )
    return false;
  return new Set(value.map((right) => right.name)).size === value.length;
}

/** The server's limit on settings for one part. */
const maxSettings = 200;

function isSetting(value: unknown): value is Setting {
  if (
    !isRecord(value) ||
    !hasOnlyKeys(value, ["name", "value", "ports", "source"]) ||
    !settingNames.includes(value.name as SettingName) ||
    typeof value.source !== "string" ||
    !value.source.trim()
  )
    return false;
  const known = value.value;
  if (value.name === "inbound_rule")
    return (
      (known === null || typeof known === "string") &&
      (value.ports === undefined || value.ports === null || typeof value.ports === "string")
    );
  return (
    (value.ports === undefined || value.ports === null) &&
    (known === null ||
      typeof known === "boolean" ||
      typeof known === "string" ||
      Number.isInteger(known))
  );
}

/** Settings as the server allows them: within the limit, each name once except inbound rules. */
function isSettings(value: unknown): value is Setting[] {
  if (value === undefined) return true;
  if (!Array.isArray(value) || value.length > maxSettings || !value.every(isSetting)) return false;
  const names = value.map((setting) => setting.name).filter((name) => name !== "inbound_rule");
  return new Set(names).size === names.length;
}

export function isGraph(value: unknown): value is GraphData {
  if (
    !isRecord(value) ||
    !hasOnlyKeys(value, ["nodes", "connections"]) ||
    !Array.isArray(value.nodes) ||
    !Array.isArray(value.connections)
  ) {
    return false;
  }

  const ids = new Set<string>();
  const nodeIds = new Set<string>();
  for (const item of value.nodes) {
    if (
      !isRecord(item) ||
      !hasOnlyKeys(item, [
        "id",
        "name",
        "kind",
        "provider",
        "region",
        "zones",
        "area",
        "settings",
        "marks",
        "evidence",
      ]) ||
      typeof item.id !== "string" ||
      !item.id ||
      typeof item.name !== "string" ||
      !item.name.trim() ||
      typeof item.kind !== "string" ||
      !item.kind.trim() ||
      !providers.includes(item.provider as Provider) ||
      !(item.region === null || item.region === undefined || typeof item.region === "string") ||
      !(
        item.zones === undefined ||
        (Array.isArray(item.zones) &&
          item.zones.every((zone: unknown) => typeof zone === "string" && zone.trim().length > 0))
      ) ||
      !(
        item.area === undefined ||
        item.area === null ||
        (typeof item.area === "string" && item.area.length <= 100)
      ) ||
      !isSettings(item.settings) ||
      !isMarks(item.marks) ||
      !isEvidence(item.evidence) ||
      ids.has(item.id)
    ) {
      return false;
    }
    ids.add(item.id);
    nodeIds.add(item.id);
  }

  for (const item of value.connections) {
    if (
      !isRecord(item) ||
      !hasOnlyKeys(item, ["id", "source", "target", "kind", "kind_status", "rights", "evidence"]) ||
      !isRights(item.rights) ||
      !(item.kind === undefined || connectionKinds.includes(item.kind as ConnectionKind)) ||
      !(item.kind_status === undefined || statuses.includes(item.kind_status as EvidenceStatus)) ||
      typeof item.id !== "string" ||
      !item.id ||
      typeof item.source !== "string" ||
      typeof item.target !== "string" ||
      !nodeIds.has(item.source) ||
      !nodeIds.has(item.target) ||
      !isEvidence(item.evidence) ||
      ids.has(item.id)
    ) {
      return false;
    }
    ids.add(item.id);
  }

  return true;
}

/**
 * A person's correction of the name and type of a part. The reading itself is kept. The cloud
 * follows the chosen type.
 */
export type Correction = {
  name: string;
  kind: string;
  provider: Provider;
  /** The database engine, for a type that can run several. */
  engine?: string;
  /** All marks that the part has after the correction. Left out when they were not changed. */
  marks?: MarkName[];
};
export type Corrections = Record<string, Correction>;

/** The server's limit on the length of a setting's value. */
const maxEngine = 100;

/** The type of a part that is not a product in the catalog. */
export const somethingElse = "unknown";
export const correctionSource = "Corrected by you in Archmorph.";

/** Corrections as the server allows them, each for a part of the reading. */
export function isCorrections(value: unknown, graph: GraphData | null): value is Corrections {
  if (!isRecord(value)) return false;
  const ids = new Set(graph?.nodes.map((node) => node.id));
  return Object.entries(value).every(
    ([id, correction]) =>
      ids.has(id) &&
      isRecord(correction) &&
      hasOnlyKeys(correction, ["name", "kind", "provider", "engine", "marks"]) &&
      (correction.marks === undefined ||
        (Array.isArray(correction.marks) &&
          correction.marks.every(isMarkName) &&
          new Set(correction.marks).size === correction.marks.length)) &&
      (correction.engine === undefined ||
        (typeof correction.engine === "string" &&
          !!correction.engine.trim() &&
          correction.engine.length <= maxEngine)) &&
      typeof correction.name === "string" &&
      !!correction.name.trim() &&
      correction.name.length <= 200 &&
      typeof correction.kind === "string" &&
      !!correction.kind.trim() &&
      correction.kind.length <= 100 &&
      providers.includes(correction.provider as Provider),
  );
}

/**
 * The settings with the engine that the person chose. What the file says stays when the type and
 * the engine are the same. Otherwise the old engine and its version no longer apply.
 */
function correctedEngine(node: GraphNode, { kind, engine }: Correction): Partial<GraphNode> {
  if (node.kind === kind && (!engine || writtenEngine(node) === engine)) return {};
  const others = node.settings?.filter(
    (setting) => setting.name !== "engine" && setting.name !== "engine_version",
  );
  if (!engine) return others ? { settings: others } : {};
  return {
    settings: [...(others ?? []), { name: "engine", value: engine, source: correctionSource }],
  };
}

/** The marks that the person chose. A mark that was already there keeps where it came from. */
function correctedMarks(node: GraphNode, { marks }: Correction): Partial<GraphNode> {
  if (!marks) return {};
  const next = marks.map(
    (name) =>
      node.marks?.find((mark) => mark.name === name) ?? {
        name,
        evidence: { source: correctionSource, status: "stated" as const },
      },
  );
  return { marks: next.length ? next : undefined };
}

/**
 * A person's correction of a link, by the ID of the link. A link that is not in the reading was
 * added by the person. A removed link stays here, so it can be found and restored.
 */
export type LinkCorrection = {
  source: string;
  target: string;
  kind: ConnectionKind;
  removed?: boolean;
};
export type LinkCorrections = Record<string, LinkCorrection>;

/** Link corrections as a saved design may hold them, each between two parts of the reading. */
export function isLinkCorrections(
  value: unknown,
  graph: GraphData | null,
): value is LinkCorrections {
  if (!isRecord(value)) return false;
  const nodeIds = new Set(graph?.nodes.map((node) => node.id));
  const readIds = new Set(graph?.connections.map((connection) => connection.id));
  // A link from a part to itself is refused, but one that was read can still be removed.
  const readSelfLink = (id: string, link: Record<string, unknown>) =>
    link.removed === true &&
    !!graph?.connections.some(
      (connection) =>
        connection.id === id &&
        connection.source === link.source &&
        connection.target === link.target,
    );
  const valid = Object.entries(value).every(
    ([id, link]) =>
      // The ID of a link that was read is kept as it was read; only added IDs are limited.
      (readIds.has(id) || (!!id.trim() && id.length <= 200)) &&
      !nodeIds.has(id) &&
      isRecord(link) &&
      hasOnlyKeys(link, ["source", "target", "kind", "removed"]) &&
      typeof link.source === "string" &&
      typeof link.target === "string" &&
      nodeIds.has(link.source) &&
      nodeIds.has(link.target) &&
      (link.source !== link.target || readSelfLink(id, link)) &&
      connectionKinds.includes(link.kind as ConnectionKind) &&
      (link.removed === undefined || typeof link.removed === "boolean"),
  );
  if (!valid || !graph) return valid;
  const links = value as LinkCorrections;
  const connections = correctLinks(graph.connections, links);
  // The corrections may not bring a design over the limit, nor link the same two parts twice.
  if (connections.length > Math.max(MAX_LINKS, graph.connections.length)) return false;
  const pairs = new Map<string, number>();
  const pair = (link: LinkEnds) => JSON.stringify([link.source, link.target]);
  for (const connection of connections)
    pairs.set(pair(connection), (pairs.get(pair(connection)) ?? 0) + 1);
  return connections.every(
    (connection) => !Object.hasOwn(links, connection.id) || pairs.get(pair(connection)) === 1,
  );
}

/** The most links a design may have, as the server allows. */
export const MAX_LINKS = 5_000;

/** The kind of a link. A design without kinds means `needs`. */
export function linkKind(link: { kind?: ConnectionKind }): ConnectionKind {
  return link.kind ?? "needs";
}

type LinkEnds = { source: string; target: string; kind?: ConnectionKind };

/** The link as a sentence that follows its meaning. */
export function linkSentence(link: LinkEnds, name: (id: string) => string) {
  const source = name(link.source);
  const target = name(link.target);
  switch (linkKind(link)) {
    case "needs":
      return `${source} needs ${target}`;
    case "sends_to":
      return `${source} sends requests to ${target}`;
    case "placed_in":
      return `${source} is placed in ${target}`;
    default:
      return `${source} is linked to ${target}. We do not know why.`;
  }
}

/** The three meanings in plain words, for the two parts of a link. */
export function linkMeanings(link: LinkEnds, name: (id: string) => string) {
  const source = name(link.source);
  const target = name(link.target);
  return [
    { kind: "needs", words: `${source} cannot work without ${target}` },
    { kind: "sends_to", words: `${source} sends requests to ${target}` },
    { kind: "placed_in", words: `${source} runs inside ${target}` },
  ] as const;
}

/** The end of a link whose failure the link passes on: the sender, or what the part relies on. */
export function linkCause(link: LinkEnds) {
  return linkKind(link) === "sends_to" ? link.source : link.target;
}

/** The answer of the failure test, as far as the effect of a link needs it. */
export type FailureAnswer = {
  affected: { node_id: string; status: "failed" | "degraded" | "unreachable" }[];
  unknown: string[];
};

export function isFailureAnswer(value: unknown): value is FailureAnswer {
  return (
    isRecord(value) &&
    Array.isArray(value.affected) &&
    value.affected.every((effect) => isRecord(effect) && typeof effect.node_id === "string") &&
    Array.isArray(value.unknown)
  );
}

/**
 * What the failure test says happens to the other end of the link when its cause stops. The
 * answer must come from the failure test on the graph that holds the link.
 */
export function linkEffect(answer: FailureAnswer, link: LinkEnds, name: (id: string) => string) {
  const cause = linkCause(link);
  const part = cause === link.source ? link.target : link.source;
  const status = answer.affected.find((effect) => effect.node_id === part)?.status;
  const stops = `If ${name(cause)} stops,`;
  if (status === "failed") return `${stops} ${name(part)} stops too.`;
  if (status === "unreachable") return `${stops} ${name(part)} cannot be reached.`;
  if (status === "degraded") return `${stops} ${name(part)} is weakened.`;
  if (answer.unknown.includes(part))
    return `${stops} we cannot tell what happens to ${name(part)}.`;
  return `${stops} ${name(part)} keeps working.`;
}

/** Why a link cannot be saved, or nothing when it can. */
export function linkProblem(
  graph: GraphData,
  link: LinkEnds & { id?: string },
  name: (id: string) => string,
) {
  if (link.source === link.target) return "A part cannot be linked to itself.";
  const full = linkLimitProblem(graph, link.id);
  if (full) return full;
  const same = graph.connections.find(
    (other) => other.id !== link.id && other.source === link.source && other.target === link.target,
  );
  // Links read twice between the same two parts must become one before either can be corrected.
  const parallel = graph.connections.some(
    (own) => own.id === link.id && own.source === link.source && own.target === link.target,
  );
  if (same && parallel)
    return `${name(link.source)} is linked to ${name(link.target)} twice. Remove one of the two links first.`;
  if (same)
    return `${name(link.source)} is already linked to ${name(link.target)}. Change what that link means instead.`;
  return "";
}

/** Why a link that is not in the graph yet cannot be added or restored, or nothing. */
export function linkLimitProblem(graph: GraphData, id?: string) {
  if (id && graph.connections.some((connection) => connection.id === id)) return "";
  if (graph.connections.length < MAX_LINKS) return "";
  return `A design can have at most ${MAX_LINKS.toLocaleString("en-US")} links. Remove one first.`;
}

/** A new ID for a link that the person adds, unique among the parts and links. */
export function newLinkId(graph: GraphData, links: LinkCorrections) {
  const used = new Set([
    ...graph.nodes.map((node) => node.id),
    ...graph.connections.map((connection) => connection.id),
    ...Object.keys(links),
  ]);
  let count = Object.keys(links).length + 1;
  while (used.has(`link-added-${count}`)) count += 1;
  return `link-added-${count}`;
}

/** The links with the person's corrections on top. Corrected links are stated by the person. */
function correctLinks(connections: GraphConnection[], links: LinkCorrections) {
  const read = new Set(connections.map((connection) => connection.id));
  const stated = {
    kind_status: "stated",
    evidence: { source: correctionSource, status: "stated" },
  } as const;
  return [
    ...connections.flatMap((connection) => {
      const link = Object.hasOwn(links, connection.id) ? links[connection.id] : undefined;
      if (!link) return [connection];
      if (link.removed) return [];
      // Rights belong to the two ends they were read for, so a link with new ends loses them.
      const { rights, ...rest } = connection;
      const sameEnds = link.source === connection.source && link.target === connection.target;
      return [
        {
          ...rest,
          ...(sameEnds && rights ? { rights } : {}),
          source: link.source,
          target: link.target,
          kind: link.kind,
          ...stated,
        },
      ];
    }),
    ...Object.entries(links)
      .filter(([id, link]) => !read.has(id) && !link.removed)
      .map(([id, { source, target, kind }]) => ({ id, source, target, kind, ...stated })),
  ];
}

/** The reading with the person's corrections on top. Corrected parts are stated by the person. */
export function applyCorrections(
  graph: GraphData,
  corrections: Corrections,
  links: LinkCorrections = {},
): GraphData {
  if (Object.keys(links).length)
    graph = { ...graph, connections: correctLinks(graph.connections, links) };
  if (!Object.keys(corrections).length) return graph;
  // Rights were read for the type and cloud of both ends, so they go when either changes.
  const changed = new Set(
    graph.nodes
      .filter((node) => {
        const correction = Object.hasOwn(corrections, node.id) ? corrections[node.id] : undefined;
        return (
          correction && (correction.kind !== node.kind || correction.provider !== node.provider)
        );
      })
      .map((node) => node.id),
  );
  return {
    ...graph,
    connections: graph.connections.map((connection) => {
      if (!connection.rights || !(changed.has(connection.source) || changed.has(connection.target)))
        return connection;
      const { rights: _, ...rest } = connection;
      return rest;
    }),
    nodes: graph.nodes.map((node) => {
      const correction = Object.hasOwn(corrections, node.id) ? corrections[node.id] : undefined;
      return correction
        ? {
            ...node,
            name: correction.name,
            kind: correction.kind,
            provider: correction.provider,
            ...correctedEngine(node, correction),
            ...correctedMarks(node, correction),
            evidence: { source: correctionSource, status: "stated" },
          }
        : node;
    }),
  };
}

export type CatalogProduct = { kind: string; match: CatalogMatch; engine?: string };

/** Each product of the catalog once, under its main Terraform type, by name. */
export function catalogProducts(catalog: Catalog): CatalogProduct[] {
  const seen = new Set<string>();
  const products: CatalogProduct[] = [];
  const add = (kind: string, match: CatalogMatch, engine?: string) => {
    if (!match.serviceName) return;
    const key = `${match.serviceName}\n${match.productIcon}`;
    if (seen.has(key)) return;
    seen.add(key);
    products.push({ kind, match, engine });
  };
  for (const [kind, match] of catalog) {
    if (!match.engines) add(kind, match);
    for (const { id, products } of match.engines ?? []) {
      const product = products[match.provider ?? ""];
      if (product?.terraform_type === kind) add(kind, { ...match, serviceName: product.name }, id);
    }
  }
  return products.sort((a, b) =>
    (a.match.serviceName ?? "").localeCompare(b.match.serviceName ?? ""),
  );
}

export function readable(value: string) {
  return value
    .replaceAll("_", " ")
    .replaceAll("-", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function readableProvider(provider: Provider) {
  if (provider === "aws") return "AWS";
  if (provider === "gcp") return "GCP";
  return readable(provider);
}
