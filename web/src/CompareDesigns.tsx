import { TriangleAlert } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { cloudNames, namer, plural, readableName, settingWords } from "./answers";
import {
  type Catalog,
  evidenceWords,
  type GraphConnection,
  type GraphData,
  type GraphNode,
  PartIcon,
  PartProduct,
  productOf,
  readable,
  type Setting,
  type SettingName,
} from "./graph";

type FieldChange = { before: unknown; after: unknown };
type Change = { id: string; fields: Record<string, FieldChange> };
type SettingChange = { name: SettingName; before: Setting | null; after: Setting | null };
type NodeChange = Change & { settings?: SettingChange[] };
type Reason = { text: string; warning?: boolean };
export type Result = {
  nodes: { added: GraphNode[]; removed: GraphNode[]; changed: NodeChange[] };
  connections: { added: GraphConnection[]; removed: GraphConnection[]; changed: Change[] };
  evidence_changes: { item_type: string; id: string; before: unknown; after: unknown }[];
};

function Values({ fields }: { fields: Record<string, FieldChange> }) {
  return (
    <ul>
      {Object.entries(fields).map(([field, value]) => (
        <li key={field}>
          {field}: {JSON.stringify(value.before)} → {JSON.stringify(value.after)}
        </li>
      ))}
    </ul>
  );
}

const internet = new Set(["0.0.0.0/0", "::/0", "*", "internet", "any"]);
const isInternet = (setting: Setting | null) =>
  typeof setting?.value === "string" && internet.has(setting.value.toLowerCase());

function settingLabel(name: SettingName) {
  if (name === "inbound_rule") return "Firewall";
  if (name === "copies") return "Copies";
  const words = settingWords[name] ?? readable(name);
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function settingValue(name: SettingName, value: Setting["value"] | undefined) {
  if (value === null || value === undefined) return "not known";
  if (typeof value === "boolean") return value ? "on" : "off";
  if (name === "backup_retention_days") return `${value} ${plural(Number(value), "day", "days")}`;
  return String(value);
}

function rule(setting: Setting) {
  const where = isInternet(setting)
    ? "the internet"
    : setting.value === null
      ? "addresses that are not known"
      : String(setting.value);
  const ports = setting.ports;
  if (!ports) return where;
  if (ports.toLowerCase() === "all") return `${where} on all ports`;
  return `${where} on ${/[-,]/.test(ports) ? "ports" : "port"} ${ports}`;
}

/** Plain words for each changed setting; a rule newly open to the internet comes first. */
function settingReasons(changes: SettingChange[] = []): Reason[] {
  const reasons = changes.map(({ name, before, after }): Reason => {
    const label = settingLabel(name);
    if (name === "inbound_rule") {
      if (!before && after)
        return { text: `${label}: now open to ${rule(after)}`, warning: isInternet(after) };
      if (before && !after) return { text: `${label}: no longer open to ${rule(before)}` };
      return { text: `${label}: changes` };
    }
    if (
      typeof after?.value === "boolean" ||
      (after?.value == null && typeof before?.value === "boolean")
    )
      return { text: `${label}: now ${settingValue(name, after?.value)}` };
    return {
      text: `${label}: ${settingValue(name, before?.value)} → ${settingValue(name, after?.value)}`,
    };
  });
  return [...reasons.filter((reason) => reason.warning), ...reasons.filter((r) => !r.warning)];
}

/** A new part that lets the internet in is as important as a rule that was changed. */
function openings(node: GraphNode): Reason[] {
  return settingReasons(
    node.settings?.map((after) => ({ name: after.name, before: null, after })),
  ).filter((reason) => reason.warning);
}

function cloud(value: unknown) {
  return typeof value === "string" ? (cloudNames[value] ?? value) : "no cloud";
}

/** The service a part used before and the one it uses now, each with its icon. */
function Swap({
  before,
  after,
  catalog,
}: {
  before: GraphNode;
  after: GraphNode;
  catalog?: Catalog;
}) {
  const side = (node: GraphNode) => {
    const match = productOf(catalog, node);
    return (
      <span className="part-product">
        <PartIcon match={match} />
        <span>{match?.serviceName ?? readable(node.kind)}</span>
      </span>
    );
  };
  return (
    <span className="part-swap">
      {side(before)}
      <span> → </span>
      {side(after)}
    </span>
  );
}

/** One part in the list: its name, then its icon and service, then what happens to it. */
function Part({
  name,
  product,
  reasons = [],
  onOpen,
  children,
}: {
  name: string;
  product: ReactNode;
  reasons?: Reason[];
  onOpen: () => void;
  children: ReactNode;
}) {
  return (
    <li className="answer-line">
      <button type="button" className="answer-item" onClick={onOpen}>
        <span>
          <b>{name}</b>
          {product}
          {reasons.map((reason) => (
            <span key={reason.text} className="answer-reason">
              {reason.warning && (
                <>
                  <TriangleAlert aria-hidden="true" size={14} /> <strong>Warning:</strong>{" "}
                </>
              )}
              {reason.text}
            </span>
          ))}
        </span>
      </button>
      {children}
    </li>
  );
}

function describe(field: string, { before, after }: FieldChange) {
  if (field === "provider") return `Moves from ${cloud(before)} to ${cloud(after)}`;
  if (field === "region") {
    if (!after)
      return before ? `Its location ${String(before)} is cleared` : "Its location is cleared";
    return before
      ? `Its location changes from ${String(before)} to ${String(after)}`
      : `Its location becomes ${String(after)}`;
  }
  if (field === "zones") {
    return Array.isArray(after) && after.length ? "Its zones change" : "Its zones are cleared";
  }
  if (field === "kind") return "Uses a different service";
  if (field === "name" && typeof before === "string") return `Renamed from ${readableName(before)}`;
  if (field === "evidence") {
    return typeof after === "object" && after && "status" in after && after.status === "inferred"
      ? "Now inferred, not read"
      : "Where this comes from changes";
  }
  return `Its ${field} changes`;
}

function sentence(newerFiles: boolean, added: number, removed: number, changed: number) {
  const counts = [
    [newerFiles ? "add" : "adds", added],
    [newerFiles ? "remove" : "removes", removed],
    [newerFiles ? "change" : "changes", changed],
  ] as const;
  const clauses = counts
    .filter(([, count]) => count)
    .map(([verb, count], index) =>
      index ? `${verb} ${count}` : `${verb} ${count} ${plural(count, "part", "parts")}`,
    );
  if (!clauses.length) return "The two versions have the same parts.";
  const last = clauses.pop();
  const subject = newerFiles ? "The newer files" : "The new version";
  return `${subject} ${clauses.length ? `${clauses.join(", ")} and ${last}` : last}.`;
}

/** Asks the server what differs between two designs. An answer to an older pair is dropped. */
export function useComparison(before: GraphData | null, after: GraphData | null) {
  const [result, setResult] = useState<Result | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState(false);
  const [requestId, setRequestId] = useState("");
  const sequence = useRef(0);
  // biome-ignore lint/correctness/useExhaustiveDependencies: compare again only when a design changes
  useEffect(() => {
    void compare();
    return () => {
      sequence.current += 1;
    };
  }, [before, after]);

  async function compare() {
    const current = ++sequence.current;
    setResult(null);
    setError(false);
    setRequestId("");
    setMessage(before && after ? "Comparing…" : "");
    if (!before || !after) return;
    try {
      const response = await fetch("/api/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ before, after }),
      });
      const data = await response.json();
      if (current !== sequence.current) return;
      if (!response.ok) {
        const requestId = data.request_id || response.headers.get("X-Request-ID");
        setError(true);
        setMessage(typeof data.detail === "string" ? data.detail : "The request failed.");
        setRequestId(requestId || "");
      } else {
        setResult(data as Result);
        setMessage("");
      }
    } catch {
      if (current === sequence.current) {
        setError(true);
        setMessage("Could not reach the server. Check your connection, then try again.");
      }
    }
  }

  return { result, message, error, requestId, compare };
}

/** The parts that changed, including those whose source changed. */
export function changedParts(result: Result) {
  const ids = new Set(result.nodes.changed.map((change) => change.id));
  for (const change of result.evidence_changes) if (change.item_type === "node") ids.add(change.id);
  return [...ids];
}

export function CompareDesigns({
  original,
  variant,
  catalog,
  newerFiles = false,
  onSelect,
}: {
  original: GraphData;
  variant: GraphData;
  catalog?: Catalog;
  /** The other version is newer Terraform files rather than a version made here. */
  newerFiles?: boolean;
  onSelect: (id: string, version: "original" | "variant") => void;
}) {
  const { result, message, error, requestId, compare } = useComparison(original, variant);

  const afterName = namer(variant);
  const beforeName = namer(original);
  const inVariant = new Set(variant.nodes.map((node) => node.id));
  const nodeById = new Map(
    [...original.nodes, ...variant.nodes].map((node) => [node.id, node] as const),
  );
  const changedFields = new Map<string, Record<string, FieldChange>>();
  const changedSettings = new Map<string, Reason[]>();
  for (const change of result?.nodes.changed ?? []) {
    changedFields.set(change.id, { ...change.fields });
    changedSettings.set(change.id, settingReasons(change.settings));
  }
  const connectionFields = new Map<string, Record<string, FieldChange>>();
  for (const change of result?.connections.changed ?? [])
    connectionFields.set(change.id, { ...change.fields });
  for (const change of result?.evidence_changes ?? []) {
    const fields = change.item_type === "node" ? changedFields : connectionFields;
    fields.set(change.id, {
      ...fields.get(change.id),
      evidence: { before: change.before, after: change.after },
    });
  }
  const changed = [...changedFields]
    .map(([id, fields]) => ({ id, fields, settings: changedSettings.get(id) ?? [] }))
    .sort(
      (a, b) =>
        Number(b.settings.some((reason) => reason.warning)) -
        Number(a.settings.some((reason) => reason.warning)),
    );
  const added = [...(result?.nodes.added ?? [])].sort(
    (a, b) => Number(openings(b).length > 0) - Number(openings(a).length > 0),
  );
  // A part newly open to the internet comes first, even when it is only changed.
  const changedFirst =
    changed.some(({ settings }) => settings.some((reason) => reason.warning)) &&
    !added.some((node) => openings(node).length > 0);
  const changedConnections = [...connectionFields].map(([id, fields]) => ({ id, fields }));
  const connectionById = new Map(
    [...original.connections, ...variant.connections].map((connection) => [
      connection.id,
      connection,
    ]),
  );
  const connectionCount =
    (result?.connections.added.length ?? 0) +
    (result?.connections.removed.length ?? 0) +
    changedConnections.length;

  const changedSection = changed.length > 0 && (
    <section aria-label="Changed">
      <h4>Changed</h4>
      <ul className="answer-list">
        {changed.map(({ id, fields, settings }) => {
          const before = original.nodes.find((node) => node.id === id);
          const after = variant.nodes.find((node) => node.id === id);
          const swapped = !!fields.kind && !!before && !!after;
          return (
            <Part
              key={id}
              name={afterName(id)}
              product={
                swapped ? (
                  <Swap before={before} after={after} catalog={catalog} />
                ) : (
                  <PartProduct node={nodeById.get(id)} catalog={catalog} />
                )
              }
              reasons={[
                ...settings.filter((reason) => reason.warning),
                ...Object.entries(fields)
                  .filter(([field]) => !swapped || (field !== "kind" && field !== "provider"))
                  .map(([field, value]) => ({ text: describe(field, value) })),
                ...settings.filter((reason) => !reason.warning),
              ]}
              onOpen={() => onSelect(id, inVariant.has(id) ? "variant" : "original")}
            >
              <details>
                <summary>Details</summary>
                <p>ID: {id}</p>
                <Values fields={fields} />
              </details>
            </Part>
          );
        })}
      </ul>
    </section>
  );

  return (
    <section className="comparison" aria-labelledby="compare-title">
      <h3 id="compare-title">What changed</h3>
      {message && (
        <div role={error ? "alert" : "status"}>
          {message}
          {error && requestId && (
            <details>
              <summary>Details</summary>Request ID: {requestId}
            </details>
          )}
        </div>
      )}
      {error && (
        <button type="button" onClick={() => void compare()}>
          Try comparison again
        </button>
      )}
      {result && (
        <div className="comparison-results">
          <h4 className="answer-sentence">
            {sentence(newerFiles, added.length, result.nodes.removed.length, changed.length)}
          </h4>
          {changedFirst && changedSection}
          {added.length > 0 && (
            <section aria-label="Added">
              <h4>Added</h4>
              <ul className="answer-list">
                {added.map((node) => (
                  <Part
                    key={node.id}
                    name={readableName(node.name)}
                    product={<PartProduct node={node} catalog={catalog} />}
                    reasons={openings(node)}
                    onOpen={() => onSelect(node.id, "variant")}
                  >
                    <details>
                      <summary>Details</summary>
                      <Values
                        fields={{
                          id: { before: null, after: node.id },
                          kind: { before: null, after: node.kind },
                        }}
                      />
                    </details>
                  </Part>
                ))}
              </ul>
            </section>
          )}
          {result.nodes.removed.length > 0 && (
            <section aria-label="Removed">
              <h4>Removed</h4>
              <ul className="answer-list">
                {result.nodes.removed.map((node) => (
                  <Part
                    key={node.id}
                    name={readableName(node.name)}
                    product={<PartProduct node={node} catalog={catalog} />}
                    onOpen={() => onSelect(node.id, "original")}
                  >
                    <details>
                      <summary>Details</summary>
                      <Values
                        fields={{
                          id: { before: node.id, after: null },
                          kind: { before: node.kind, after: null },
                        }}
                      />
                    </details>
                  </Part>
                ))}
              </ul>
            </section>
          )}
          {!changedFirst && changedSection}
          {connectionCount > 0 && (
            <section aria-label="Connections">
              <h4>Connections</h4>
              <ul className="answer-list">
                {result.connections.added.map((connection) => (
                  <li key={`added-${connection.id}`}>
                    Added: {afterName(connection.source)} needs {afterName(connection.target)}
                  </li>
                ))}
                {result.connections.removed.map((connection) => (
                  <li key={`removed-${connection.id}`}>
                    Removed: {beforeName(connection.source)} needs {beforeName(connection.target)}
                  </li>
                ))}
                {changedConnections.map(({ id, fields }) => {
                  const connection = connectionById.get(id);
                  return (
                    <li key={`changed-${id}`}>
                      Changed:{" "}
                      {connection
                        ? `${afterName(connection.source)} needs ${afterName(connection.target)}`
                        : "a connection"}
                      <ul>
                        {Object.entries(fields).map(([field, value]) => (
                          <li key={field}>{describe(field, value)}</li>
                        ))}
                      </ul>
                      <details>
                        <summary>Details</summary>
                        <p>ID: {id}</p>
                        <Values fields={fields} />
                      </details>
                    </li>
                  );
                })}
              </ul>
            </section>
          )}
        </div>
      )}
    </section>
  );
}

/** In one sentence, what a change did to the parts of a design, such as "2 parts added, 1 removed." */
export function changeSentence(added: number, removed: number, changed: number) {
  const clauses = (
    [
      ["added", added],
      ["removed", removed],
      ["changed", changed],
    ] as const
  )
    .filter(([, count]) => count)
    .map(([verb, count], index) =>
      index ? `${count} ${verb}` : `${count} ${plural(count, "part", "parts")} ${verb}`,
    );
  return clauses.length ? `${clauses.join(", ")}.` : "Nothing changed.";
}

/** What the last change did to a design, with the names of the parts that it touched. */
export function DesignChanges({
  before,
  after,
  comparison,
  onOpen,
}: {
  before: GraphData;
  after: GraphData;
  comparison: ReturnType<typeof useComparison>;
  onOpen: (id: string) => void;
}) {
  const { result, message, error, compare } = comparison;
  const afterName = namer(after);
  const beforeName = namer(before);
  const changed = result ? changedParts(result) : [];
  const removed = new Map(result?.nodes.removed.map((node) => [node.id, node]));
  const groups = result
    ? ([
        ["Added", result.nodes.added.map((node) => node.id)],
        ["Removed", [...removed.keys()]],
        ["Changed", changed],
      ] as const)
    : [];
  // A connection whose source alone changed has changed too.
  const connections = result
    ? result.connections.added.length +
      result.connections.removed.length +
      result.connections.changed.length +
      result.evidence_changes.filter((change) => change.item_type === "connection").length
    : 0;
  return (
    <section className="design-changes" aria-label="What the change did">
      <div role={error ? "alert" : "status"}>
        {error ? (
          <p>The design was changed, but the differences could not be shown.</p>
        ) : result ? (
          <p className="answer-sentence">
            {groups.some(([, ids]) => ids.length) || !connections
              ? changeSentence(
                  result.nodes.added.length,
                  result.nodes.removed.length,
                  changed.length,
                )
              : "No parts changed, only how they connect."}
          </p>
        ) : (
          message && <p>{message}</p>
        )}
      </div>
      {error && (
        <button type="button" onClick={() => void compare()}>
          Try comparison again
        </button>
      )}
      {groups.map(
        ([label, ids]) =>
          ids.length > 0 && (
            <div key={label} className="design-change-group">
              <h4>{label}</h4>
              <ul>
                {ids.map((id) => {
                  const node = removed.get(id);
                  return (
                    <li key={id}>
                      {node ? (
                        // A removed part is no longer on the canvas, so it opens here and cannot be changed.
                        <details className="design-change-removed">
                          <summary className="design-change-name">{beforeName(id)}</summary>
                          <p>{readable(node.kind)}</p>
                          <p>{node.evidence.source}</p>
                          <p>{evidenceWords[node.evidence.status]}</p>
                        </details>
                      ) : (
                        <button
                          type="button"
                          className="design-change-name"
                          onClick={() => onOpen(id)}
                        >
                          {afterName(id)}
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          ),
      )}
    </section>
  );
}
