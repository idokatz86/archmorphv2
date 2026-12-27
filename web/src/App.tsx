import { useRef, useState } from "react";
import exampleGraphJson from "../public/examples/three-tier.json?raw";
import { CompareDesigns } from "./CompareDesigns";
import { type Design, DesignFiles, type MorphResult } from "./DesignFiles";
import { type GraphData, GraphView, type NodeAnnotation } from "./GraphView";
import {
  CaptureStep,
  type Cloud,
  MorphStep,
  type RequestState,
  type ShipResult,
  ShipStep,
  type StressResult,
  StressStep,
} from "./StudioSteps";

const exampleTerraform = `provider "aws" {
  region = "us-east-1"
}

resource "aws_lb" "shop" {}
resource "aws_ecs_service" "shop" {
  load_balancer = aws_lb.shop.arn
  database = aws_db_instance.shop.id
  bucket = aws_s3_bucket.shop.id
  queue = aws_sqs_queue.orders.id
}
resource "aws_db_instance" "shop" {}
resource "aws_s3_bucket" "shop" {}
resource "aws_sqs_queue" "orders" {}
resource "aws_lambda_function" "fulfillment" {
  queue = aws_sqs_queue.orders.id
}
`;

type Capture = GraphData & { warnings: string[] };
type Operation = "capture" | "morph" | "stress" | "ship";
const emptyRequest: RequestState = { loading: false, message: "" };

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
  const [ship, setShip] = useState<ShipResult | null>(null);
  const [graphRevision, setGraphRevision] = useState(0);
  const [selection, setSelection] = useState<{ id: string; revision: number } | null>(null);
  const [requests, setRequests] = useState<Record<Operation, RequestState>>({
    capture: emptyRequest,
    morph: emptyRequest,
    stress: emptyRequest,
    ship: emptyRequest,
  });
  const sequence = useRef<Record<Operation, number>>({ capture: 0, morph: 0, stress: 0, ship: 0 });
  const graph = version === "variant" && variant ? variant.graph : original;

  function invalidate(...operations: Operation[]) {
    for (const operation of operations) sequence.current[operation] += 1;
    setRequests((previous) => {
      const next = { ...previous };
      for (const operation of operations) next[operation] = emptyRequest;
      return next;
    });
    if (operations.includes("ship")) setShip(null);
  }

  async function post<T>(
    operation: Operation,
    path: string,
    body: unknown,
    success: string,
    apply: (data: T) => void,
  ) {
    const current = ++sequence.current[operation];
    setRequests((previous) => ({
      ...previous,
      [operation]: { loading: true, message: "Working…" },
    }));
    const updateRequest = (state: RequestState) =>
      setRequests((previous) => ({ ...previous, [operation]: state }));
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
        invalidate("morph", "stress", "ship");
        setOriginal({ nodes: data.nodes, connections: data.connections });
        setGraphRevision((revision) => revision + 1);
        setSelection(null);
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
      invalidate("stress", "ship");
      setVariant(data);
      setGraphRevision((revision) => revision + 1);
      setSelection(null);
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

  function runShip() {
    if (!graph) return;
    setShip(null);
    void post<ShipResult>("ship", "/api/ship", { graph }, "Export complete.", setShip);
  }

  function openDesign(design: Design) {
    invalidate("capture", "morph", "stress", "ship");
    setTerraform(design.terraform);
    setOriginal(design.original);
    setWarnings(design.warnings);
    setVariant(design.variant);
    setVariantDescription(design.variantDescription);
    setVersion(design.version);
    setCloud(design.cloud);
    setMorphType(design.morphType);
    setStress(null);
    setFailureType(design.failureType);
    setFailureValue(design.failureValue);
    setSelection(null);
    setGraphRevision((revision) => revision + 1);
  }

  function selectVersion(next: "original" | "variant") {
    if (version === next) return;
    invalidate("stress", "ship");
    setVersion(next);
    setStress(null);
    setFailureValue("");
    if (
      !(next === "original" ? original : variant?.graph)?.nodes.some((node) => node.zones?.length)
    )
      setFailureType("node");
  }

  const annotations: Record<string, NodeAnnotation> = Object.create(null);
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
        <h1 id="page-title">Reshape any system. Test before you build.</h1>
      </section>

      <div className="workspace">
        <section className="studio" aria-labelledby="studio-title">
          <h2 id="studio-title">Studio</h2>
          <div className="studio-steps">
            <DesignFiles
              design={{
                formatVersion: 1,
                terraform,
                original,
                warnings,
                variant,
                variantDescription,
                version,
                cloud,
                morphType,
                failureType,
                failureValue,
              }}
              onOpen={openDesign}
            />
            <CaptureStep
              terraform={terraform}
              onChange={(value) => {
                if (value !== terraform) invalidate("capture");
                setTerraform(value);
              }}
              onExample={() => {
                if (terraform !== exampleTerraform) invalidate("capture");
                setTerraform(exampleTerraform);
              }}
              onCapture={capture}
              warnings={warnings}
              request={requests.capture}
            />
            <MorphStep
              original={original}
              morphType={morphType}
              cloud={cloud}
              onMorphType={(value) => {
                if (value !== morphType) invalidate("morph");
                setMorphType(value);
              }}
              onCloud={(value) => {
                if (value !== cloud) invalidate("morph");
                setCloud(value);
              }}
              onMorph={morph}
              request={requests.morph}
            />
            <StressStep
              graph={graph}
              failureType={failureType}
              failureValue={failureValue}
              onFailureType={(value) => {
                if (value !== failureType) invalidate("stress");
                setFailureType(value);
                setFailureValue("");
                setStress(null);
              }}
              onFailureValue={(value) => {
                if (value !== failureValue) invalidate("stress");
                setFailureValue(value);
                setStress(null);
              }}
              onStress={runStress}
              stress={stress}
              request={requests.stress}
            />
            <ShipStep graph={graph} result={ship} onShip={runShip} request={requests.ship} />
          </div>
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
                    setSelection(null);
                    selectVersion("original");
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
                    setSelection(null);
                    selectVersion("variant");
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
          <GraphView
            key={`${graphRevision}-${version}-${selection?.revision ?? 0}`}
            graph={graph ?? exampleGraph}
            annotations={graph ? annotations : undefined}
            initialSelectedId={selection?.id}
          />
          {original && variant && (
            <CompareDesigns
              key={graphRevision}
              original={original}
              variant={variant.graph}
              onSelect={(id, next) => {
                selectVersion(next);
                setSelection((previous) => ({ id, revision: (previous?.revision ?? 0) + 1 }));
              }}
            />
          )}
        </section>
      </div>
    </main>
  );
}
