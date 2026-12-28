import { useState } from "react";
import type { GraphData } from "./GraphView";

export type Cloud = "aws" | "azure" | "gcp";
export type RequestState = {
  loading: boolean;
  message: string;
  requestId?: string;
  error?: boolean;
};
export type StressResult = {
  affected: { node_id: string; status: "failed" | "degraded"; path: string[] }[];
  unknown: string[];
  affected_count: number;
  unaffected_count: number;
};
export type ShipResult = { files: Record<string, string>; message: string; validated: boolean };

export function RequestMessage({ request }: { request: RequestState }) {
  return request.message ? (
    <div className="request-message" role={request.error ? "alert" : "status"}>
      {request.message}
      {request.error && request.requestId && (
        <details>
          <summary>Details</summary>
          Request ID: {request.requestId}
        </details>
      )}
    </div>
  ) : null;
}

export function MorphStep({
  original,
  morphType,
  cloud,
  onMorphType,
  onCloud,
  onMorph,
  request,
  variantDescription,
}: {
  original: GraphData | null;
  variantDescription: string;
  morphType: "cloud" | "agent-ready";
  cloud: Cloud;
  onMorphType: (value: "cloud" | "agent-ready") => void;
  onCloud: (value: Cloud) => void;
  onMorph: () => void;
  request: RequestState;
}) {
  return (
    <section className="studio-step" aria-labelledby="morph-title">
      <h3 id="morph-title">Change your system</h3>
      {!original?.nodes.length && <p>Capture a graph with components first.</p>}
      <label htmlFor="morph-type">Change</label>
      <select
        id="morph-type"
        value={morphType}
        onChange={(e) => onMorphType(e.target.value as typeof morphType)}
      >
        <option value="cloud">Move to another cloud</option>
        <option value="agent-ready">Make agent-ready</option>
      </select>
      <label htmlFor="cloud">Cloud</label>
      <select id="cloud" value={cloud} onChange={(e) => onCloud(e.target.value as Cloud)}>
        <option value="aws">AWS</option>
        <option value="azure">Azure</option>
        <option value="gcp">GCP</option>
      </select>
      <button
        className="primary-action"
        type="button"
        disabled={!original?.nodes.length}
        onClick={onMorph}
      >
        Create new version
      </button>
      <RequestMessage request={request} />
      {variantDescription && <p>New version: {variantDescription}</p>}
    </section>
  );
}

export function ShipStep({
  graph,
  result,
  onShip,
  request,
}: {
  graph: GraphData | null;
  result: ShipResult | null;
  onShip: () => void;
  request: RequestState;
}) {
  const [copyMessage, setCopyMessage] = useState("");
  const findings = result?.files["decision.md"]
    ?.split(/(?=^## )/m)
    .filter((section) => /^## (Unsupported nodes|Open decisions)\s*$/m.test(section))
    .join("\n");
  const terraformFindings = result?.files["main.tf"]
    ?.split("\n")
    .filter((line) => /^\s*#/.test(line) && /TODO|not configured/i.test(line))
    .join("\n");

  function download(name: string, content: string) {
    const url = URL.createObjectURL(new Blob([content], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="studio-step" aria-labelledby="ship-title">
      <h3 id="ship-title">Export</h3>
      <p>This is a starting point to review, not ready to deploy.</p>
      {!graph?.nodes.length && <p>Capture a graph with components first.</p>}
      <button type="button" disabled={!graph?.nodes.length} onClick={onShip}>
        Export shown graph
      </button>
      <RequestMessage request={request} />
      {result && (
        <div className="ship-result">
          <p>{result.message}</p>
          <h4>Incomplete, unsupported and open decisions</h4>
          <pre>
            {" "}
            {[terraformFindings, findings].filter(Boolean).join("\n\n") ||
              "See the decision record for details."}
          </pre>
          <p role="status">{copyMessage}</p>
          {Object.entries(result.files).map(([name, content]) => (
            <section key={name} className="export-file" aria-label={name}>
              <h4>{name}</h4>
              <div className="button-row">
                <button
                  type="button"
                  onClick={() => {
                    if (!navigator.clipboard) {
                      setCopyMessage(`Could not copy ${name}.`);
                      return;
                    }
                    void navigator.clipboard.writeText(content).then(
                      () => setCopyMessage(`Copied ${name}.`),
                      () => setCopyMessage(`Could not copy ${name}.`),
                    );
                  }}
                >
                  Copy {name}
                </button>
                <button type="button" onClick={() => download(name, content)}>
                  Download {name}
                </button>
              </div>
              <pre>
                <code>{content}</code>
              </pre>
            </section>
          ))}
        </div>
      )}
    </section>
  );
}
