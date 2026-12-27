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

function RequestMessage({ request }: { request: RequestState }) {
  return request.message ? (
    <p className="request-message" role={request.error ? "alert" : "status"}>
      {request.message}
      {request.requestId && <> Request ID: {request.requestId}</>}
    </p>
  ) : null;
}

export function CaptureStep({
  terraform,
  onChange,
  onExample,
  onCapture,
  warnings,
  request,
}: {
  terraform: string;
  onChange: (value: string) => void;
  onExample: () => void;
  onCapture: () => void;
  warnings: string[];
  request: RequestState;
}) {
  return (
    <section className="studio-step" aria-labelledby="capture-title">
      <p className="eyebrow">01</p>
      <h3 id="capture-title">Capture</h3>
      <label htmlFor="terraform">Terraform</label>
      <textarea
        id="terraform"
        rows={6}
        value={terraform}
        onChange={(e) => onChange(e.target.value)}
      />
      <p>Content is sent to the server and not stored. Remove secrets before submitting.</p>
      <div className="button-row">
        <button type="button" onClick={onExample}>
          Load example
        </button>
        <button type="button" onClick={onCapture}>
          Capture Terraform
        </button>
      </div>
      <RequestMessage request={request} />
      {warnings.length > 0 && (
        <div className="warnings">
          <h4>Capture warnings</h4>
          <ul>
            {warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

export function MorphStep({
  original,
  morphType,
  cloud,
  onMorphType,
  onCloud,
  onMorph,
  request,
}: {
  original: GraphData | null;
  morphType: "cloud" | "agent-ready";
  cloud: Cloud;
  onMorphType: (value: "cloud" | "agent-ready") => void;
  onCloud: (value: Cloud) => void;
  onMorph: () => void;
  request: RequestState;
}) {
  return (
    <section className="studio-step" aria-labelledby="morph-title">
      <p className="eyebrow">02</p>
      <h3 id="morph-title">Morph</h3>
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
      <button type="button" disabled={!original?.nodes.length} onClick={onMorph}>
        Morph graph
      </button>
      <RequestMessage request={request} />
    </section>
  );
}

export function StressStep({
  graph,
  failureType,
  failureValue,
  onFailureType,
  onFailureValue,
  onStress,
  stress,
  request,
}: {
  graph: GraphData | null;
  failureType: "node" | "zone" | "region";
  failureValue: string;
  onFailureType: (value: "node" | "zone" | "region") => void;
  onFailureValue: (value: string) => void;
  onStress: () => void;
  stress: StressResult | null;
  request: RequestState;
}) {
  const hasZones = !!graph?.nodes.some((node) => node.zones?.length);
  return (
    <section className="studio-step" aria-labelledby="stress-title">
      <p className="eyebrow">03</p>
      <h3 id="stress-title">Stress</h3>
      {!graph?.nodes.length && <p>Capture a graph with components first.</p>}
      <label htmlFor="failure-type">Fail a</label>
      <select
        id="failure-type"
        value={failureType}
        aria-describedby={!hasZones ? "zone-unavailable" : undefined}
        onChange={(e) => onFailureType(e.target.value as typeof failureType)}
      >
        <option value="node">Node</option>
        <option value="zone" disabled={!hasZones}>
          Zone
        </option>
        <option value="region">Region</option>
      </select>
      {!hasZones && <p id="zone-unavailable">Zone failures need zone information in the graph.</p>}
      <label htmlFor="failure-value">
        {failureType === "node"
          ? "Component"
          : failureType === "zone"
            ? "Zone name"
            : "Region name"}
      </label>
      {failureType === "node" ? (
        <select
          id="failure-value"
          value={failureValue || graph?.nodes[0]?.id || ""}
          onChange={(e) => onFailureValue(e.target.value)}
        >
          {!graph?.nodes.length && <option value="">No components</option>}
          {graph?.nodes.map((node) => (
            <option key={node.id} value={node.id}>
              {node.name} ({node.id})
            </option>
          ))}
        </select>
      ) : (
        <input
          id="failure-value"
          value={failureValue}
          onChange={(e) => onFailureValue(e.target.value)}
        />
      )}
      <button type="button" disabled={!graph?.nodes.length} onClick={onStress}>
        Test failure
      </button>
      <RequestMessage request={request} />
      {stress && (
        <p>
          {stress.affected_count} affected; {stress.unaffected_count} unaffected;{" "}
          {stress.unknown.length} with unknown location. Select a component for its path.
        </p>
      )}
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
      <p className="eyebrow">04</p>
      <h3 id="ship-title">Ship</h3>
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
