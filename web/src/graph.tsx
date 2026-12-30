import {
  Archive,
  Ban,
  Box,
  CircleHelp,
  Database,
  GitFork,
  Inbox,
  Link2,
  type LucideIcon,
  MessageSquare,
  Network,
  Plus,
  Server,
  Shield,
  TriangleAlert,
  Zap,
} from "lucide-react";
import { useState } from "react";
import type { TagKind, Tone } from "./answers";

export type EvidenceStatus = "observed" | "inferred" | "stated";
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
  settings?: Setting[];
  evidence: Evidence;
};

export type ConnectionKind = "needs" | "sends_to" | "placed_in" | "unknown";
const connectionKinds: ConnectionKind[] = ["needs", "sends_to", "placed_in", "unknown"];

export type GraphConnection = {
  id: string;
  source: string;
  target: string;
  kind?: ConnectionKind;
  kind_status?: EvidenceStatus;
  evidence: Evidence;
};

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
};

export type HighlightPath = { path: string[]; tone: Tone };

export type CapabilityKind = "runs" | "data" | "messages" | "connects" | "protects" | "other";
export type GraphPanelMode = "details" | "list" | "search" | "none";

export const providers: Provider[] = ["aws", "azure", "gcp", "other"];
export const statuses: EvidenceStatus[] = ["observed", "inferred", "stated"];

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
        "settings",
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
      !isSettings(item.settings) ||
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
      !hasOnlyKeys(item, ["id", "source", "target", "kind", "kind_status", "evidence"]) ||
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
      hasOnlyKeys(correction, ["name", "kind", "provider", "engine"]) &&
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
  return Object.entries(value).every(
    ([id, link]) =>
      !!id.trim() &&
      id.length <= 200 &&
      !nodeIds.has(id) &&
      isRecord(link) &&
      hasOnlyKeys(link, ["source", "target", "kind", "removed"]) &&
      typeof link.source === "string" &&
      typeof link.target === "string" &&
      nodeIds.has(link.source) &&
      nodeIds.has(link.target) &&
      link.source !== link.target &&
      connectionKinds.includes(link.kind as ConnectionKind) &&
      (link.removed === undefined || typeof link.removed === "boolean"),
  );
}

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

/**
 * What happens when one end of the link fails, in the words of the failure test. `graph` holds
 * the link, because other links between the same parts change the answer.
 */
export function linkEffect(
  graph: GraphData,
  link: LinkEnds & { id?: string },
  name: (id: string) => string,
) {
  const source = name(link.source);
  const target = name(link.target);
  const others = graph.connections.filter((other) => other.id !== link.id);
  const kindOf = (id: string) => graph.nodes.find((node) => node.id === id)?.kind;
  switch (linkKind(link)) {
    case "needs":
      return `If ${target} stops, ${source} stops too.`;
    case "sends_to": {
      const sender = others.find(
        (other) =>
          linkKind(other) === "sends_to" &&
          other.target === link.target &&
          other.source !== link.source,
      );
      return sender
        ? `If ${source} stops, ${target} is weakened. ${name(sender.source)} also sends requests to it.`
        : `If ${source} stops, ${target} cannot be reached.`;
    }
    case "placed_in": {
      const same = others.find(
        (other) =>
          linkKind(other) === "placed_in" &&
          other.source === link.source &&
          other.target !== link.target &&
          kindOf(other.target) === kindOf(link.target),
      );
      return same
        ? `If ${target} stops, ${source} is weakened. It is also placed in ${name(same.target)}.`
        : `If ${target} stops, ${source} stops too.`;
    }
    default:
      return `If ${target} stops, we cannot tell what happens to ${source}.`;
  }
}

/** Why a link cannot be saved, or nothing when it can. */
export function linkProblem(
  graph: GraphData,
  link: LinkEnds & { id?: string },
  name: (id: string) => string,
) {
  if (link.source === link.target) return "A part cannot be linked to itself.";
  const same = graph.connections.find(
    (other) => other.id !== link.id && other.source === link.source && other.target === link.target,
  );
  if (same)
    return `${name(link.source)} is already linked to ${name(link.target)}. Change what that link means instead.`;
  return "";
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
      return [
        { ...connection, source: link.source, target: link.target, kind: link.kind, ...stated },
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
  return {
    ...graph,
    nodes: graph.nodes.map((node) => {
      const correction = Object.hasOwn(corrections, node.id) ? corrections[node.id] : undefined;
      return correction
        ? {
            ...node,
            name: correction.name,
            kind: correction.kind,
            provider: correction.provider,
            ...correctedEngine(node, correction),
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
