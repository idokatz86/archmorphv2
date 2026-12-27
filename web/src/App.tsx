import { useRef, useState } from "react";
import exampleGraphJson from "../public/examples/three-tier.json?raw";
import { type GraphData, GraphView, type NodeAnnotation } from "./GraphView";

const exampleTerraform = `provider "aws" {
  region = "us-east-1"
}

resource "aws_lambda_function" "application" {
  role = aws_iam_role.application.arn
}

resource "aws_iam_role" "application" {}
`;

type Cloud = "aws" | "azure" | "gcp";
type Capture = GraphData & { warnings: string[] };
type MorphEntry = {
  node_id: string;
  original_kind: string;
  new_kind: string;
  verdict: string;
  differences: string[];
  location_required: boolean;
};
type MorphResult = {
  graph: GraphData;
  report?: { entries: MorphEntry[] };
  added?: { node_id: string; risk: string; control: string }[];
};
type StressResult = {
  affected: { node_id: string; status: "failed" | "degraded"; path: string[] }[];
  unknown: string[];
  affected_count: number;
  unaffected_count: number;
};
type Operation = "capture" | "morph" | "stress";
type RequestState = {
  loading: boolean;
  message: string;
  operation?: Operation;
  sequence?: number;
  requestId?: string;
  error?: boolean;
};

const exampleGraph: unknown = JSON.parse(exampleGraphJson);

export function App() {
  const [terraform, setTerraform] = useState("");
  const [original, setOriginal] = useState<GraphData | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [variant, setVariant] = useState<MorphResult | null>(null);
  const [variantDescription, setVariantDescription] = useState("");
  const [version, setVersion] = useState<"original" | "variant">("original");
  const [cloud, setCloud] = useState<Cloud>("azure");
  const [morphType, setMorphType] = useState<"cloud" | "agent-ready">("cloud");
  const [failureType, setFailureType] = useState<"node" | "zone" | "region">("node");
  const [failureValue, setFailureValue] = useState("");
  const [stress, setStress] = useState<StressResult | null>(null);
  const [request, setRequest] = useState<RequestState>({ loading: false, message: "" });
  const sequence = useRef<Record<Operation, number>>({ capture: 0, morph: 0, stress: 0 });
  const graph = version === "variant" && variant ? variant.graph : original;
  const hasZones = !!graph?.nodes.some((node) => node.zones?.length);

  function invalidate(...operations: Operation[]) {
    for (const operation of operations) sequence.current[operation] += 1;
    setRequest((previous) =>
      previous.operation && operations.includes(previous.operation)
        ? { loading: false, message: "" }
        : previous,
    );
  }

  async function post<T>(
    operation: Operation,
    path: string,
    body: unknown,
    success: string,
    apply: (data: T) => void,
  ) {
    const current = ++sequence.current[operation];
    setRequest({ loading: true, message: "Working…", operation, sequence: current });
    const updateRequest = (state: RequestState) =>
      setRequest((previous) =>
        previous.operation === operation && previous.sequence === current
          ? { ...state, operation, sequence: current }
          : previous,
      );
    try {
      const response = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await response.json();
      if (current !== sequence.current[operation]) return;
      const requestId = data.request_id || response.headers.get("X-Request-ID") || undefined;
      if (!response.ok) {
        updateRequest({
          loading: false,
          error: true,
          message: typeof data.detail === "string" ? data.detail : "The request failed.",
          requestId,
        });
        return;
      }
      apply(data as T);
      updateRequest({ loading: false, message: success, requestId });
    } catch {
      if (current === sequence.current[operation]) {
        updateRequest({
          loading: false,
          error: true,
          message: "Could not reach the server. Try again.",
        });
      }
    }
  }

  function capture() {
    void post<Capture>(
      "capture",
      "/api/capture/terraform",
      { files: { "main.tf": terraform } },
      "Capture complete.",
      (data) => {
        invalidate("morph", "stress");
        setOriginal({ nodes: data.nodes, connections: data.connections });
        setWarnings(data.warnings);
        setVariant(null);
        setVersion("original");
        setStress(null);
        setFailureValue("");
        if (!data.nodes.some((node) => node.zones?.length)) setFailureType("node");
      },
    );
  }

  function morph() {
    if (!original) return;
    const body =
      morphType === "cloud"
        ? { graph: original, target_cloud: cloud }
        : { graph: original, cloud, access: [] };
    void post<MorphResult>("morph", `/api/morph/${morphType}`, body, "Morph complete.", (data) => {
      invalidate("stress");
      setVariant(data);
      setVariantDescription(
        `${morphType === "cloud" ? "Cloud morph" : "Agent-ready"} · ${cloud.toUpperCase()}`,
      );
      setVersion("variant");
      setStress(null);
      setFailureValue("");
      if (!data.graph.nodes.some((node) => node.zones?.length)) setFailureType("node");
    });
  }

  function runStress() {
    if (!graph) return;
    const value = failureType === "node" ? failureValue || graph.nodes[0]?.id || "" : failureValue;
    void post<StressResult>(
      "stress",
      "/api/stress/failure",
      { graph, failure: { type: failureType, value } },
      "Stress test complete.",
      setStress,
    );
  }

  const annotations: Record<string, NodeAnnotation> = {};
  if (variant && graph) {
    for (const entry of variant.report?.entries ?? []) {
      annotations[entry.node_id] = {
        verdict: entry.verdict.replaceAll("_", " "),
        differences: [
          `${entry.original_kind} → ${entry.new_kind}`,
          ...entry.differences,
          ...(entry.location_required ? ["Choose a new location before deployment."] : []),
        ],
      };
    }
    for (const node of original?.nodes ?? []) {
      if (!annotations[node.id]) annotations[node.id] = { verdict: "unchanged", differences: [] };
    }
    for (const part of variant.added ?? []) {
      annotations[part.node_id] = { verdict: "added", differences: [part.risk, part.control] };
    }
  }
  for (const id of stress?.unknown ?? []) {
    annotations[id] = { ...annotations[id], unknown: true };
  }
  for (const effect of stress?.affected ?? []) {
    annotations[effect.node_id] = {
      ...annotations[effect.node_id],
      status: effect.status,
      path: effect.path,
    };
  }

  return (
    <main className="page-shell">
      <header className="masthead">
        <p className="wordmark">Archmorph</p>
        <p className="release-status">In development</p>
      </header>
      <section className="hero" aria-labelledby="page-title">
        <p className="eyebrow">A neutral place to think</p>
        <h1 id="page-title">Reshape any system. Test before you build.</h1>
        <p className="promise">
          One live model of a system that you can reshape in any direction and test before you
          build.
        </p>
      </section>

      <section className="studio" aria-labelledby="studio-title">
        <h2 id="studio-title">Studio</h2>
        <div className="studio-steps">
          <section className="studio-step" aria-labelledby="capture-title">
            <p className="eyebrow">01</p>
            <h3 id="capture-title">Capture</h3>
            <label htmlFor="terraform">Terraform</label>
            <textarea
              id="terraform"
              rows={10}
              value={terraform}
              onChange={(event) => {
                if (event.target.value !== terraform) invalidate("capture");
                setTerraform(event.target.value);
              }}
            />
            <p>Content is sent to the server and not stored. Remove secrets before submitting.</p>
            <div className="button-row">
              <button
                type="button"
                onClick={() => {
                  if (terraform !== exampleTerraform) invalidate("capture");
                  setTerraform(exampleTerraform);
                }}
              >
                Load example
              </button>
              <button type="button" onClick={capture}>
                Capture Terraform
              </button>
            </div>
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
          <section className="studio-step" aria-labelledby="morph-title">
            <p className="eyebrow">02</p>
            <h3 id="morph-title">Morph</h3>
            {!original?.nodes.length && <p>Capture a graph with components first.</p>}
            <label htmlFor="morph-type">Change</label>
            <select
              id="morph-type"
              value={morphType}
              onChange={(event) => {
                if (event.target.value !== morphType) invalidate("morph");
                setMorphType(event.target.value as typeof morphType);
              }}
            >
              <option value="cloud">Move to another cloud</option>
              <option value="agent-ready">Make agent-ready</option>
            </select>
            <label htmlFor="cloud">Cloud</label>
            <select
              id="cloud"
              value={cloud}
              onChange={(event) => {
                if (event.target.value !== cloud) invalidate("morph");
                setCloud(event.target.value as Cloud);
              }}
            >
              <option value="aws">AWS</option>
              <option value="azure">Azure</option>
              <option value="gcp">GCP</option>
            </select>
            <button type="button" disabled={!original?.nodes.length} onClick={morph}>
              Morph graph
            </button>
          </section>
          <section className="studio-step" aria-labelledby="stress-title">
            <p className="eyebrow">03</p>
            <h3 id="stress-title">Stress</h3>
            {!graph?.nodes.length && <p>Capture a graph with components first.</p>}
            <label htmlFor="failure-type">Fail a</label>
            <select
              id="failure-type"
              value={failureType}
              aria-describedby={!hasZones ? "zone-unavailable" : undefined}
              onChange={(event) => {
                if (event.target.value !== failureType) invalidate("stress");
                setFailureType(event.target.value as typeof failureType);
                setFailureValue("");
                setStress(null);
              }}
            >
              <option value="node">Node</option>
              <option value="zone" disabled={!hasZones}>
                Zone
              </option>
              <option value="region">Region</option>
            </select>
            {!hasZones && (
              <p id="zone-unavailable">Zone failures need zone information in the graph.</p>
            )}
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
                onChange={(event) => {
                  if (event.target.value !== failureValue) invalidate("stress");
                  setFailureValue(event.target.value);
                  setStress(null);
                }}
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
                onChange={(event) => {
                  if (event.target.value !== failureValue) invalidate("stress");
                  setFailureValue(event.target.value);
                  setStress(null);
                }}
              />
            )}
            <button type="button" disabled={!graph?.nodes.length} onClick={runStress}>
              Test failure
            </button>
            {stress && (
              <p>
                {stress.affected_count} affected; {stress.unaffected_count} unaffected;{" "}
                {stress.unknown.length} with unknown location. Select a component for its path.
              </p>
            )}
          </section>
        </div>
        {request.message && (
          <p className="request-message" role={request.error ? "alert" : "status"}>
            {request.message}
            {request.requestId && <> Request ID: {request.requestId}</>}
          </p>
        )}
      </section>

      <section className="example-section" aria-labelledby="example-title">
        <div className="section-heading">
          <div>
            <p className="eyebrow">{graph ? "Your graph" : "Try the graph explorer"}</p>
            <h2 id="example-title">{graph ? "Architecture graph" : "Explore an example"}</h2>
          </div>
          {!graph && <p className="planned-note">Synthetic three-tier architecture</p>}
        </div>
        {variant && (
          <fieldset className="version-picker">
            <legend>Graph version</legend>
            <label>
              <input
                type="radio"
                name="version"
                checked={version === "original"}
                onChange={() => {
                  if (version !== "original") invalidate("stress");
                  setVersion("original");
                  setStress(null);
                  setFailureValue("");
                  if (!original?.nodes.some((node) => node.zones?.length)) setFailureType("node");
                }}
              />{" "}
              Original
            </label>
            <label>
              <input
                type="radio"
                name="version"
                checked={version === "variant"}
                onChange={() => {
                  if (version !== "variant") invalidate("stress");
                  setVersion("variant");
                  setStress(null);
                  setFailureValue("");
                  if (!variant.graph.nodes.some((node) => node.zones?.length))
                    setFailureType("node");
                }}
              />{" "}
              New version
            </label>
          </fieldset>
        )}
        {variant && (
          <p>
            New version: {variantDescription}. Verdicts and differences describe this morph, even
            when viewing the original.
          </p>
        )}
        <GraphView graph={graph ?? exampleGraph} annotations={graph ? annotations : undefined} />
      </section>
      <footer className="page-footer">
        <p>Ship exports are planned.</p>
      </footer>
    </main>
  );
}
