import { useEffect, useRef, useState } from "react";
import type { GraphConnection, GraphData, GraphNode } from "./GraphView";

type FieldChange = { before: unknown; after: unknown };
type Change = { id: string; fields: Record<string, FieldChange> };
type Result = {
  nodes: { added: GraphNode[]; removed: GraphNode[]; changed: Change[] };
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

function Snapshot({ value, label }: { value: GraphNode; label: string }) {
  return (
    <div>
      {label}:
      <ul>
        {Object.entries(value).map(([field, content]) => (
          <li key={field}>
            {field}: {JSON.stringify(content)}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function CompareDesigns({
  original,
  variant,
  onSelect,
}: {
  original: GraphData;
  variant: GraphData;
  onSelect: (id: string, version: "original" | "variant") => void;
}) {
  const [open, setOpen] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState(false);
  const [requestId, setRequestId] = useState("");
  const sequence = useRef(0);
  useEffect(
    () => () => {
      sequence.current += 1;
    },
    [],
  );

  async function compare() {
    const current = ++sequence.current;
    setResult(null);
    setError(false);
    setRequestId("");
    setMessage("Comparing…");
    try {
      const response = await fetch("/api/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ before: original, after: variant }),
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
        setMessage("Could not reach the server. Try again.");
      }
    }
  }

  return (
    <section className="comparison" aria-labelledby="compare-title">
      <h3 id="compare-title">What changed</h3>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => {
          if (open) {
            sequence.current += 1;
            setOpen(false);
            setResult(null);
            setMessage("");
          } else {
            setOpen(true);
            void compare();
          }
        }}
      >
        {open ? "Close comparison" : "What changed"}
      </button>
      {open && message && (
        <div role={error ? "alert" : "status"}>
          {message}
          {error && requestId && (
            <details>
              <summary>Details</summary>Request ID: {requestId}
            </details>
          )}
        </div>
      )}
      {open && error && (
        <button type="button" onClick={() => void compare()}>
          Try comparison again
        </button>
      )}
      {open && result && (
        <div className="comparison-results">
          <h4>Added components</h4>
          {result.nodes.added.length ? (
            <ul>
              {result.nodes.added.map((node) => (
                <li key={node.id}>
                  <button type="button" onClick={() => onSelect(node.id, "variant")}>
                    {node.name} ({node.id})
                  </button>
                  <Snapshot label="New values" value={node} />
                </li>
              ))}
            </ul>
          ) : (
            <p>None</p>
          )}
          <h4>Removed components</h4>
          {result.nodes.removed.length ? (
            <ul>
              {result.nodes.removed.map((node) => (
                <li key={node.id}>
                  <button type="button" onClick={() => onSelect(node.id, "original")}>
                    {node.name} ({node.id})
                  </button>
                  <Snapshot label="Old values" value={node} />
                </li>
              ))}
            </ul>
          ) : (
            <p>None</p>
          )}
          <h4>Changed components</h4>
          {result.nodes.changed.length ? (
            <ul>
              {result.nodes.changed.map((node) => (
                <li key={node.id}>
                  <button type="button" onClick={() => onSelect(node.id, "variant")}>
                    {variant.nodes.find((item) => item.id === node.id)?.name ?? node.id} ({node.id})
                  </button>
                  <Values fields={node.fields} />
                </li>
              ))}
            </ul>
          ) : (
            <p>None</p>
          )}
          <h4>Added connections</h4>
          {result.connections.added.length ? (
            <ul>
              {result.connections.added.map((connection) => (
                <li key={connection.id}>
                  {connection.id}: {connection.source} → {connection.target}
                </li>
              ))}
            </ul>
          ) : (
            <p>None</p>
          )}
          <h4>Removed connections</h4>
          {result.connections.removed.length ? (
            <ul>
              {result.connections.removed.map((connection) => (
                <li key={connection.id}>
                  {connection.id}: {connection.source} → {connection.target}
                </li>
              ))}
            </ul>
          ) : (
            <p>None</p>
          )}
          <h4>Changed connections</h4>
          {result.connections.changed.length ? (
            <ul>
              {result.connections.changed.map((connection) => (
                <li key={connection.id}>
                  {connection.id}
                  <Values fields={connection.fields} />
                </li>
              ))}
            </ul>
          ) : (
            <p>None</p>
          )}
          <h4>Evidence changes</h4>
          {result.evidence_changes.length ? (
            <ul>
              {result.evidence_changes.map((change) => (
                <li key={`${change.item_type}-${change.id}`}>
                  {change.item_type === "node" ? (
                    <button
                      type="button"
                      onClick={() =>
                        onSelect(
                          change.id,
                          variant.nodes.some((node) => node.id === change.id)
                            ? "variant"
                            : "original",
                        )
                      }
                    >
                      Component {change.id}
                    </button>
                  ) : (
                    <>Connection {change.id}</>
                  )}
                  <Values fields={{ evidence: change }} />
                </li>
              ))}
            </ul>
          ) : (
            <p>None</p>
          )}
        </div>
      )}
    </section>
  );
}
