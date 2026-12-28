import { useRef, useState } from "react";
import { type CaptureKind, type CaptureMode, CaptureStep, detectKind } from "./CaptureStep";
import { CompareDesigns } from "./CompareDesigns";
import { type Design, DesignFiles, type MorphResult } from "./DesignFiles";
import { type GraphData, GraphView, type NodeAnnotation } from "./GraphView";
import { type Answer, type Question, StressStep } from "./StressStep";
import {
  type Cloud,
  MorphStep,
  type RequestState,
  type ShipResult,
  ShipStep,
  type StressResult,
} from "./StudioSteps";
import { type Panel, Workspace } from "./Workspace";

type Capture = GraphData & { warnings: string[] };
type Operation = "capture" | "morph" | "stress" | "ship";
const emptyRequest: RequestState = { loading: false, message: "" };

export function App() {
  const [terraform, setTerraform] = useState("");
  const [captureKind, setCaptureKind] = useState<CaptureKind>("terraform");
  const [captureMode, setCaptureMode] = useState<CaptureMode>("auto");
  const [draft, setDraft] = useState("");
  const [description, setDescription] = useState("");
  const [diagram, setDiagram] = useState<File | null>(null);
  const [original, setOriginal] = useState<GraphData | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [variant, setVariant] = useState<MorphResult | null>(null);
  const [variantDescription, setVariantDescription] = useState("");
  const [version, setVersion] = useState<"original" | "variant">("original");
  const [cloud, setCloud] = useState<Cloud>("azure");
  const [morphType, setMorphType] = useState<"cloud" | "agent-ready">("cloud");
  const [failureType, setFailureType] = useState<"node" | "zone" | "region">("node");
  const [failureValue, setFailureValue] = useState("");
  const [question, setQuestion] = useState<Question>("failure");
  const [multiplier, setMultiplier] = useState("2");
  const [stress, setStress] = useState<Answer | null>(null);
  const [ship, setShip] = useState<ShipResult | null>(null);
  const [graphRevision, setGraphRevision] = useState(0);
  const [selection, setSelection] = useState<{ id: string; revision: number } | null>(null);
  const [panel, setPanel] = useState<Panel>(null);
  const designFiles = useRef<{ save: () => void; open: () => void }>(null);
  const [requests, setRequests] = useState<Record<Operation, RequestState>>({
    capture: emptyRequest,
    morph: emptyRequest,
    stress: emptyRequest,
    ship: emptyRequest,
  });
  const sequence = useRef<Record<Operation, number>>({ capture: 0, morph: 0, stress: 0, ship: 0 });
  const controllers = useRef<Partial<Record<Operation, AbortController>>>({});
  const graph = version === "variant" && variant ? variant.graph : original;
  const uncertain =
    original?.nodes.filter(
      (node) => node.evidence.status === "inferred" || node.kind === "unknown",
    ) ?? [];

  function invalidate(...operations: Operation[]) {
    for (const operation of operations) {
      sequence.current[operation] += 1;
      controllers.current[operation]?.abort();
    }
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
    body: unknown | Promise<unknown>,
    success: string,
    apply: (data: T) => void,
  ) {
    const current = ++sequence.current[operation];
    controllers.current[operation]?.abort();
    const controller = new AbortController();
    controllers.current[operation] = controller;
    setRequests((previous) => ({
      ...previous,
      [operation]: { loading: true, message: "Working…" },
    }));
    const updateRequest = (state: RequestState) =>
      setRequests((previous) => ({ ...previous, [operation]: state }));
    try {
      const payload = body instanceof Promise ? await body : body;
      if (current !== sequence.current[operation]) return;
      const response = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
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

  function capture(example?: string) {
    const kind = example === undefined ? captureKind : "terraform";
    let body: unknown | Promise<unknown> = { files: { "main.tf": example ?? terraform } };
    if (kind === "description") body = { text: description };
    if (kind === "diagram") {
      if (!diagram) return;
      body = new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () =>
          resolve({ name: diagram.name, data: String(reader.result).split(",")[1] });
        reader.onerror = () => reject(new Error("Could not read the image."));
        reader.readAsDataURL(diagram);
      });
    }
    void post<Capture>("capture", `/api/capture/${kind}`, body, "Capture complete.", (data) => {
      invalidate("morph", "stress", "ship");
      setOriginal({ nodes: data.nodes, connections: data.connections });
      setPanel(null);
      setGraphRevision((revision) => revision + 1);
      setSelection(null);
      setWarnings(
        data.nodes.length
          ? data.warnings
          : [...data.warnings, "No parts found. Check your input and try again."],
      );
      setVariant(null);
      setVersion("original");
      setStress(null);
      setFailureValue("");
      if (!data.nodes.some((node) => node.zones?.length)) setFailureType("node");
    });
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

  function runStress(receiver?: string) {
    if (!graph) return;
    const value =
      receiver ??
      (question !== "failure" || failureType === "node"
        ? failureValue || graph.nodes[0]?.id || ""
        : failureValue);
    setStress(null);
    if (question === "failure") {
      void post<StressResult>(
        "stress",
        "/api/stress/failure",
        { graph, failure: { type: failureType, value } },
        "Stress test complete.",
        (data) => setStress({ kind: "failure", data }),
      );
    } else if (question === "compromise") {
      void post<Extract<Answer, { kind: "compromise" }>["data"]>(
        "stress",
        "/api/stress/compromise",
        { graph, node_id: value },
        "Stress test complete.",
        (data) => setStress({ kind: "compromise", data }),
      );
    } else {
      void post<Extract<Answer, { kind: "traffic" }>["data"]>(
        "stress",
        "/api/stress/traffic",
        { graph, node_id: value, multiplier: Number(multiplier) },
        "Stress test complete.",
        (data) => setStress({ kind: "traffic", data }),
      );
    }
  }

  function runShip() {
    if (!graph) return;
    setShip(null);
    void post<ShipResult>("ship", "/api/ship", { graph }, "Export complete.", setShip);
  }

  function openDesign(design: Design) {
    invalidate("capture", "morph", "stress", "ship");
    setTerraform(design.terraform);
    setCaptureKind(design.captureKind ?? "terraform");
    const savedKind = design.captureKind ?? "terraform";
    const savedDraft =
      savedKind === "description"
        ? (design.description ?? "")
        : savedKind === "diagram"
          ? ""
          : design.terraform;
    setDraft(savedDraft);
    setCaptureMode(
      savedKind !== "diagram" && detectKind(savedDraft, savedKind) !== savedKind
        ? savedKind
        : "auto",
    );
    setDescription(design.description ?? "");
    setDiagram(null);
    setOriginal(design.original);
    setWarnings(design.warnings);
    setVariant(design.variant);
    setVariantDescription(design.variantDescription);
    setVersion(design.version);
    setCloud(design.cloud);
    setMorphType(design.morphType);
    setStress(null);
    setQuestion(design.question ?? "failure");
    setMultiplier(design.multiplier ?? "2");
    setFailureType(design.failureType);
    setFailureValue(design.failureValue);
    setSelection(null);
    setPanel(null);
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
  const failure =
    (panel === "test" || panel === "details" || panel === "list") && stress?.kind === "failure"
      ? stress.data
      : null;
  for (const id of failure?.unknown ?? []) {
    annotations[id] = { ...annotations[id], unknown: true };
  }
  for (const effect of failure?.affected ?? []) {
    annotations[effect.node_id] = {
      ...annotations[effect.node_id],
      status: effect.status,
      path: effect.path,
    };
  }
  if (stress?.kind === "compromise") {
    for (const entry of stress.data.reachable) {
      annotations[entry.node_id] = {
        ...annotations[entry.node_id],
        result: `Reachable: ${entry.sensitivity}`,
        path: entry.path,
        note: `Steps: ${entry.steps}; tool gateway: ${entry.crosses_tool_gateway ? "yes" : "no"}; approval step: ${entry.crosses_approval_step ? "yes" : "no"}.`,
      };
    }
  }
  if (stress?.kind === "traffic") {
    for (const entry of stress.data.affected) {
      annotations[entry.node_id] = {
        ...annotations[entry.node_id],
        result: entry.status,
        path: entry.path,
        note: [entry.note, entry.buffer_warning].filter(Boolean).join(" "),
      };
    }
  }

  function startOver(clearInput: boolean) {
    if (original && !window.confirm("Start again? Unsaved work will be lost.")) return;
    invalidate("capture", "morph", "stress", "ship");
    setOriginal(null);
    setVariant(null);
    setStress(null);
    setWarnings([]);
    setSelection(null);
    setPanel(null);
    if (clearInput) {
      setTerraform("");
      setDescription("");
      setDiagram(null);
      setCaptureKind("terraform");
      setCaptureMode("auto");
      setDraft("");
    }
  }

  return (
    <>
      <div className="design-file-controls">
        <DesignFiles
          ref={designFiles}
          design={{
            formatVersion: 1,
            terraform,
            captureKind,
            description: description.length <= 20_000 ? description : "",
            original,
            warnings,
            variant,
            variantDescription,
            version,
            cloud,
            morphType,
            question,
            multiplier,
            failureType,
            failureValue,
          }}
          onOpen={openDesign}
        />
      </div>
      {!graph?.nodes.length ? (
        <main className="start-screen">
          <header className="start-header">
            <div className="brand">
              <span className="brand-mark" aria-hidden="true" /> <strong>Archmorph</strong>
            </div>
            <button type="button" onClick={() => designFiles.current?.open()}>
              Open a design
            </button>
          </header>
          <div className="start-content">
            <h1>What does your system look like?</h1>
            <p>Show it. Then move it, break it and improve it before you build.</p>
            <CaptureStep
              key={graphRevision}
              kind={captureKind}
              mode={captureMode}
              onMode={setCaptureMode}
              draft={draft}
              onDraft={(value) => {
                if (value !== draft) invalidate("capture");
                setDraft(value);
              }}
              onKind={(value) => {
                if (value !== captureKind) invalidate("capture");
                setCaptureKind(value);
              }}
              onChange={(value) => {
                if (value !== terraform) invalidate("capture");
                setTerraform(value);
              }}
              onCapture={capture}
              onDescription={(value) => {
                if (value !== description) invalidate("capture");
                setDescription(value);
              }}
              file={diagram}
              onFile={(value) => {
                invalidate("capture");
                setDiagram(value);
              }}
              onCancel={() => {
                invalidate("capture");
                setRequests((previous) => ({
                  ...previous,
                  capture: { loading: false, message: "Capture cancelled." },
                }));
              }}
              warnings={warnings}
              graph={original}
              request={requests.capture}
            />
          </div>
          <p className="start-note">
            Pictures and descriptions are read by an AI model in Azure. Terraform is read without
            AI. Archmorph stores nothing.
          </p>
        </main>
      ) : (
        <Workspace
          panel={panel}
          onPanel={setPanel}
          hasVariant={!!variant}
          version={version}
          onVersion={(next) => {
            setSelection(null);
            selectVersion(next);
          }}
          warningCount={warnings.length + uncertain.length}
          onNew={() => startOver(true)}
          onOtherText={() => startOver(false)}
          onOpen={() => designFiles.current?.open()}
          onSave={() => designFiles.current?.save()}
          panelContent={
            <>
              <div hidden={panel !== "change"}>
                <MorphStep
                  original={original}
                  variantDescription={variant ? variantDescription : ""}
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
              </div>
              <div hidden={panel !== "test"}>
                <StressStep
                  graph={graph}
                  question={question}
                  onQuestion={(value) => {
                    if (value !== question) {
                      invalidate("stress");
                      setStress(null);
                      setFailureType("node");
                      setFailureValue("");
                    }
                    setQuestion(value);
                  }}
                  multiplier={multiplier}
                  onMultiplier={(value) => {
                    if (value !== multiplier) {
                      invalidate("stress");
                      setStress(null);
                    }
                    setMultiplier(value);
                  }}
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
                  onStress={() => runStress()}
                  onReceiver={(id) => {
                    setFailureValue(id);
                    runStress(id);
                  }}
                  onSelect={(id) => {
                    setSelection((previous) => ({ id, revision: (previous?.revision ?? 0) + 1 }));
                    setPanel("details");
                  }}
                  stress={stress}
                  request={requests.stress}
                />
              </div>
              <div hidden={panel !== "export"}>
                <ShipStep graph={graph} result={ship} onShip={runShip} request={requests.ship} />
              </div>
              {panel === "warnings" && (
                <section className="studio-step">
                  <h3>Things to check</h3>
                  <ul>
                    {warnings.map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                    {uncertain.map((node) => (
                      <li key={node.id}>
                        {node.name}: {node.evidence.status}
                        {node.kind === "unknown" ? ", unknown kind" : ""}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              <div hidden={panel !== "compare"}>
                {panel !== "compare" ? null : original && variant ? (
                  <CompareDesigns
                    key={graphRevision}
                    original={original}
                    variant={variant.graph}
                    onSelect={(id, next) => {
                      selectVersion(next);
                      setSelection((previous) => ({ id, revision: (previous?.revision ?? 0) + 1 }));
                      setPanel("details");
                    }}
                  />
                ) : (
                  <section className="studio-step">
                    <h3>Compare versions</h3>
                    <p>Create a new version first to compare it with your original.</p>
                  </section>
                )}
              </div>
            </>
          }
        >
          <GraphView
            key={`${graphRevision}-${version}-${selection?.revision ?? 0}`}
            graph={graph}
            annotations={annotations}
            failureHighlight={panel === "test" && stress?.kind === "failure"}
            initialSelectedId={selection?.id}
            panelMode={
              panel === "details" || panel === "list" || panel === "search" ? panel : "none"
            }
            onNodeSelect={(node) => setPanel(node ? "details" : null)}
            onPanelClose={() => setPanel(null)}
          />
        </Workspace>
      )}
    </>
  );
}
