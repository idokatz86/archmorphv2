import { X } from "lucide-react";
import {
  Component,
  lazy,
  type ReactNode,
  Suspense,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { AboutDesign, type DesignNotes, type Proposal } from "./AboutDesign";
import {
  type Answer,
  type CompromiseData,
  type FailureData,
  type FailureType,
  type Line,
  movedTo,
  summarize,
  type TrafficData,
  tagInfo,
} from "./answers";
import {
  type CaptureKind,
  type CaptureMode,
  CaptureStep,
  detectKind,
  isProse,
} from "./CaptureStep";
import { CompareDesigns, changedParts, DesignChanges, useComparison } from "./CompareDesigns";
import { type AgentAccess, type Design, DesignFiles, type MorphResult } from "./DesignFiles";
import {
  applyCorrections,
  type Catalog,
  type Correction,
  type Corrections,
  type GraphData,
  type HighlightPath,
  type LinkCorrection,
  type LinkCorrections,
  linkKind,
  type NodeAnnotation,
  newLinkId,
} from "./graph";
import { PromisesStep } from "./PromisesStep";
import { type Draft, type PromiseItem, promiseMarks, togglePart } from "./promises";
import { type Question, StressStep, type TestStage, validMultiplier } from "./StressStep";
import {
  type Cloud,
  download,
  MorphStep,
  PictureStep,
  ReportStep,
  type RequestState,
  type ShipResult,
  ShipStep,
} from "./StudioSteps";
import { usePromises } from "./usePromises";
import { type Panel, Workspace } from "./Workspace";

const loadGraphView = () =>
  lazy(() => import("./GraphView").then((m) => ({ default: m.GraphView })));

/** A canvas that cannot load leaves the workspace, its panels and Save in place. */
class CanvasBoundary extends Component<
  { children: ReactNode; onRetry: () => void },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="graph-loading" role="alert">
        <p>
          The picture of your system could not load. Check your connection, then try again. Your
          work is kept, and you can still save it.
        </p>
        <button
          className="graph-retry"
          type="button"
          onClick={() => {
            this.props.onRetry();
            this.setState({ failed: false });
          }}
        >
          Try again
        </button>
      </div>
    );
  }
}

/** The cloud that most parts of a design are in. */
function mainCloud(graph: GraphData | null): Cloud | undefined {
  const count = (cloud: Cloud) =>
    graph?.nodes.filter((node) => node.provider === cloud).length ?? 0;
  const clouds: Cloud[] = ["aws", "azure", "gcp"];
  const [first] = clouds.sort((a, b) => count(b) - count(a));
  return first && count(first) ? first : undefined;
}

type Capture = GraphData & { warnings: string[] };
/** Newer Terraform files as they were read, so using them keeps the text and the graph together. */
type Newer = { graph: GraphData; warnings: string[]; terraform: string };
/** A test answer and the question it answers. */
type TestState = {
  question: Question;
  multiplier: string;
  stress: Answer | null;
  testStage: TestStage;
  failureType: "node" | "zone" | "region";
  failureValue: string;
};
type Operation = "design" | "capture" | "newer" | "morph" | "stress" | "ship" | "report";
const emptyRequest: RequestState = { loading: false, message: "" };
const noCorrections: Corrections = {};
const noLinks: LinkCorrections = {};
const noPromises: PromiseItem[] = [];
type Edits = { parts: Corrections; links: LinkCorrections };
/** Everything that "Use the newer files from now on" replaces, so it can be undone. */
type Adopted = {
  terraform: string;
  captureKind: CaptureKind;
  captureMode: CaptureMode;
  draft: string;
  description: string;
  proposal: Proposal | null;
  steps: Step[];
  original: GraphData | null;
  corrections: Corrections;
  linkCorrections: LinkCorrections;
  history: { past: Edits[]; future: Edits[] };
  warnings: string[];
  variant: MorphResult | null;
  variantDescription: string;
  version: "original" | "variant";
  test: TestState;
  newer: Newer;
  newerTerraform: string;
};
const noHistory = { past: [] as Edits[], future: [] as Edits[] };
/** A design before a change that the person asked for, and that change. */
type Step = { proposal: Proposal; graph: GraphData; change: string };
/** How many changes of a design can be undone. They are not saved. */
const maxSteps = 10;

/** The change that a step undoes, on one line. */
function stepName({ change }: Step) {
  const line = change.replace(/\s+/g, " ").trim();
  return line.length > 120 ? `${line.slice(0, 119)}…` : line;
}

/** Panels that show the marks of a test result on the graph. */
function showsMarks(panel: Panel) {
  return panel === "test" || panel === "details" || panel === "list";
}

// Every error says what happened and what to do next.
function failureMessage(status: number, detail: string, retryAfter: string | null) {
  if (status === 401 || status === 403)
    return `${detail} Ask the person who runs Archmorph for access, or sign in with another account.`;
  if (status === 503 && /not set up/i.test(detail))
    return `${detail} Paste Terraform instead, which is read without AI, or ask the person who runs Archmorph to add a model.`;
  if (((status === 429 && !retryAfter) || status >= 500) && !/try again/i.test(detail))
    return `${detail} Wait a moment, then try again.`;
  return detail;
}

export function App() {
  const [terraform, setTerraform] = useState("");
  const [captureKind, setCaptureKind] = useState<CaptureKind>("terraform");
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [designReplaced, setDesignReplaced] = useState(false);
  /** The designs before the changes that the person asked for, the latest last. */
  const [steps, setSteps] = useState<Step[]>([]);
  /** The design before and after the last change, until the person does something else. */
  const [designChange, setDesignChange] = useState<{ before: GraphData; after: GraphData } | null>(
    null,
  );
  const comparison = useComparison(designChange?.before ?? null, designChange?.after ?? null);
  const [captureMode, setCaptureMode] = useState<CaptureMode>("auto");
  const [draft, setDraft] = useState("");
  const [description, setDescription] = useState("");
  const [diagram, setDiagram] = useState<File | null>(null);
  const [original, setOriginal] = useState<GraphData | null>(null);
  const [corrections, setCorrections] = useState<Corrections>(noCorrections);
  const [linkCorrections, setLinkCorrections] = useState<LinkCorrections>(noLinks);
  const [history, setHistory] = useState(noHistory);
  const [announcement, setAnnouncement] = useState({ text: "", count: 0 });
  const [warnings, setWarnings] = useState<string[]>([]);
  const [variant, setVariant] = useState<MorphResult | null>(null);
  const [catalog, setCatalog] = useState<Catalog>();
  const [variantDescription, setVariantDescription] = useState("");
  const [version, setVersion] = useState<"original" | "variant">("original");
  const [cloud, setCloud] = useState<Cloud>("azure");
  const [morphType, setMorphType] = useState<"cloud" | "agent-ready">("cloud");
  const [failureType, setFailureType] = useState<"node" | "zone" | "region">("node");
  const [failureValue, setFailureValue] = useState("");
  const [question, setQuestion] = useState<Question>("failure");
  const [multiplier, setMultiplier] = useState("2");
  const [stress, setStress] = useState<Answer | null>(null);
  const [testStage, setTestStage] = useState<TestStage>("choose");
  const [focusLine, setFocusLine] = useState<Line | null>(null);
  const [promises, setPromises] = useState<PromiseItem[]>(noPromises);
  const [promiseDraft, setPromiseDraft] = useState<Draft | null>(null);
  const [openPromise, setOpenPromise] = useState<string | null>(null);
  const [ship, setShip] = useState<ShipResult | null>(null);
  const [graphRevision, setGraphRevision] = useState(0);
  const [GraphView, setGraphView] = useState(loadGraphView);
  const [selection, setSelection] = useState<{ id: string; revision: number } | null>(null);
  const [panel, setPanel] = useState<Panel>(null);
  // Export keeps the marks of a result that were shown when it opened, so they are in the picture.
  const [panelBefore, setPanelBefore] = useState<Panel>(null);
  const [marksInExport, setMarksInExport] = useState(false);
  if (panel !== panelBefore) {
    setPanelBefore(panel);
    if (panel === "export") setMarksInExport(showsMarks(panelBefore));
  }
  // Newer Terraform files are only compared and shown; they are not saved with the design.
  const [compareWith, setCompareWith] = useState<"variant" | "newer">("variant");
  const [newerTerraform, setNewerTerraform] = useState("");
  const [newer, setNewer] = useState<Newer | null>(null);
  const [newerShown, setNewerShown] = useState(false);
  const [newerRevision, setNewerRevision] = useState(0);
  const [adopted, setAdopted] = useState<Adopted | null>(null);
  // The test answer of the design while newer files are shown, given back when it is shown again.
  const [beforeNewer, setBeforeNewer] = useState<TestState | null>(null);
  // Read when newer files arrive, because the version shown may have changed during the read.
  const newerShownNow = useRef(false);
  const designFiles = useRef<{ save: () => void; open: () => void }>(null);
  const [requests, setRequests] = useState<Record<Operation, RequestState>>({
    design: emptyRequest,
    capture: emptyRequest,
    newer: emptyRequest,
    morph: emptyRequest,
    stress: emptyRequest,
    ship: emptyRequest,
    report: emptyRequest,
  });
  const [systemName, setSystemName] = useState("");
  const sequence = useRef<Record<Operation, number>>({
    design: 0,
    capture: 0,
    newer: 0,
    morph: 0,
    stress: 0,
    ship: 0,
    report: 0,
  });
  const controllers = useRef<Partial<Record<Operation, AbortController>>>({});
  // The reading stays as it was; the person's corrections are applied on top of it.
  const corrected = useMemo(
    () => original && applyCorrections(original, corrections, linkCorrections),
    [original, corrections, linkCorrections],
  );
  const shown = newerShown && newer ? "newer" : version;
  const graph =
    shown === "newer" && newer
      ? newer.graph
      : version === "variant" && variant
        ? variant.graph
        : corrected;
  const promiseAnswers = usePromises(graph, shown, promises);
  const brokenPromises = promises.filter((promise) => {
    const answer = promiseAnswers.answerOf(promise);
    return answer && !answer.old && answer.verdict.answer === "broken";
  }).length;
  const uncertain =
    corrected?.nodes.filter(
      (node) => node.evidence.status === "inferred" || node.kind === "unknown",
    ) ?? [];

  function invalidate(...changed: Operation[]) {
    // A report that is still being written is as old as the exported files.
    const operations: Operation[] = changed.includes("ship") ? [...changed, "report"] : changed;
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
          message: failureMessage(
            response.status,
            typeof data.detail === "string" ? data.detail : "The request failed.",
            response.headers.get("Retry-After"),
          ),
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
          message: "Could not reach the server. Check your connection, then try again.",
        });
      }
    }
  }

  function capture(example?: string) {
    const kind = example === undefined ? captureKind : "terraform";
    let body: unknown | Promise<unknown> = { files: { "main.tf": example ?? terraform } };
    if (isProse(kind)) body = { text: description };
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
    const path = kind === "design" ? "/api/design" : `/api/capture/${kind}`;
    void post<Capture & { design?: DesignNotes }>("capture", path, body, "", (data) => {
      invalidate("design", "morph", "stress", "ship");
      setProposal(data.design ? { text: description, notes: data.design } : null);
      setSteps([]);
      setDesignChange(null);
      setDesignReplaced(false);
      dropNewer();
      setOriginal({ nodes: data.nodes, connections: data.connections });
      setSystemName("");
      cloudForAgents(data);
      resetCorrections();
      // On a phone the panel would cover the picture that the person waits for.
      setPanel(data.design && !window.matchMedia?.("(max-width: 700px)").matches ? "about" : null);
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

  /** New agent parts belong next to the rest of a design, so they start in its cloud. */
  function cloudForAgents(graph: GraphData) {
    if (morphType === "agent-ready") setCloud(mainCloud(graph) ?? cloud);
  }

  /** Shows another design in place of this one. Everything that was made from it goes. */
  function replaceDesign(next: Proposal, graph: GraphData, message: string) {
    invalidate("design", "morph", "stress", "ship");
    dropNewer();
    setProposal(next);
    setDesignReplaced(true);
    setDesignChange(null);
    setOriginal(graph);
    cloudForAgents(graph);
    resetCorrections();
    setVariant(null);
    setVersion("original");
    clearTest();
    setFailureValue("");
    setSelection(null);
    setGraphRevision((revision) => revision + 1);
    setAnnouncement(({ count }) => ({ text: message, count: count + 1 }));
  }

  function changeDesign(change: string) {
    if (!proposal || !corrected) return;
    const earlier = { proposal, graph: corrected, change };
    setDesignChange(null);
    const { text, notes } = proposal;
    const body = { text, change, current: corrected, notes };
    // The next change must know this one too. The limit is that of the server.
    const agreed = `${text}\n\nChanged later: ${change}`;
    void post<Capture & { design: DesignNotes }>("design", "/api/design", body, "", (data) => {
      const after = { nodes: data.nodes, connections: data.connections };
      replaceDesign(
        { text: agreed.length > 20_000 ? text : agreed, notes: data.design },
        after,
        "The design was changed.",
      );
      setWarnings(data.warnings);
      setSteps((previous) => [...previous, earlier].slice(-maxSteps));
      setDesignChange({ before: earlier.graph, after });
    });
  }

  function goBackToDesign() {
    const step = steps.at(-1);
    if (!step) return;
    replaceDesign(
      step.proposal,
      step.graph,
      `Undone: ${stepName(step)}. The design before is back.`,
    );
    setSteps(steps.slice(0, -1));
  }

  function morph(access: AgentAccess = {}) {
    if (!corrected) return;
    invalidate("design");
    setDesignChange(null);
    const body =
      morphType === "cloud"
        ? { graph: corrected, target_cloud: cloud }
        : {
            graph: corrected,
            cloud,
            access: Object.entries(access).map(([node_id, mode]) => ({ node_id, access: mode })),
          };
    void post<MorphResult>("morph", `/api/morph/${morphType}`, body, "", (data) => {
      invalidate("stress", "ship");
      setVariant({ ...data, cloud, ...(morphType === "agent-ready" ? { access } : {}) });
      setGraphRevision((revision) => revision + 1);
      setSelection(null);
      setVariantDescription(
        `${morphType === "cloud" ? "Moved to another cloud" : "Ready for AI agents"} · ${cloud.toUpperCase()}`,
      );
      setVersion("variant");
      showNewer(false);
      setBeforeNewer(null);
      clearTest();
      setFailureValue("");
      if (!data.graph.nodes.some((node) => node.zones?.length)) setFailureType("node");
    });
  }

  /** Promises are checked again by themselves, so a change of the design does not close them. */
  function clearTest(stage?: TestStage) {
    invalidate("stress");
    setStress(null);
    setFocusLine(null);
    setTestStage((current) => stage ?? (current === "promises" ? current : "choose"));
  }

  function setAllPromises(next: PromiseItem[]) {
    promiseAnswers.forget();
    setPromises(next);
    setPromiseDraft(null);
    setOpenPromise(null);
  }

  function runStress(value: string, type: FailureType = "node") {
    if (!graph) return;
    if (question === "traffic" && !validMultiplier(multiplier)) return;
    setStress(null);
    setFocusLine(null);
    setFailureType(question === "failure" ? type : "node");
    setFailureValue(value);
    setTestStage("result");
    if (question === "failure") {
      void post<FailureData>(
        "stress",
        "/api/stress/failure",
        { graph, failure: { type, value } },
        "",
        (data) => setStress({ kind: "failure", data, failure: { type, value } }),
      );
    } else if (question === "compromise") {
      void post<CompromiseData>(
        "stress",
        "/api/stress/compromise",
        { graph, node_id: value },
        "",
        (data) => setStress({ kind: "compromise", data, start: value }),
      );
    } else {
      void post<TrafficData>(
        "stress",
        "/api/stress/traffic",
        { graph, node_id: value, multiplier: Number(multiplier) },
        "",
        (data) => setStress({ kind: "traffic", data, start: value }),
      );
    }
  }

  function runShip() {
    if (!graph) return;
    setShip(null);
    void post<ShipResult>("ship", "/api/ship", { graph }, "", setShip);
  }

  // The report is about the corrected design and its move, or about the parts added for agents.
  const reportCloud = variant?.report ? movedTo(variant, cloud) : undefined;
  const reportGraph = variant?.added ? variant.graph : corrected;
  function runReport() {
    void post<{ name: string; html: string }>(
      "report",
      "/api/report",
      {
        graph: reportGraph,
        target_cloud: reportCloud,
        title: systemName,
        warnings: warnings.slice(0, 200).map((warning) => warning.slice(0, 1000)),
        warning_count: warnings.length,
        // A proposed design is explained in the report: what, why, and what is still open.
        notes: proposal?.notes,
      },
      "The report was downloaded. It opens in any browser.",
      ({ name, html }) => download(name, html, "text/html"),
    );
  }

  function openDesign(design: Design) {
    invalidate("design", "capture", "morph", "stress", "ship");
    dropNewer();
    setTerraform(design.terraform);
    setCaptureKind(design.captureKind ?? "terraform");
    const savedKind = design.captureKind ?? "terraform";
    const savedDraft = isProse(savedKind)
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
    setProposal(design.proposal ?? null);
    setSteps([]);
    setDesignChange(null);
    setDiagram(null);
    setOriginal(design.original);
    setSystemName("");
    resetCorrections(design.corrections, design.linkCorrections);
    setWarnings(design.warnings);
    setVariant(design.variant);
    setVariantDescription(design.variantDescription);
    setVersion(design.version);
    setCloud(design.cloud);
    setMorphType(design.morphType);
    setStress(null);
    setFocusLine(null);
    setTestStage("choose");
    setQuestion(design.question ?? "failure");
    setMultiplier(design.multiplier ?? "2");
    setFailureType(design.failureType);
    setFailureValue(design.failureValue);
    setAllPromises(design.promises ?? noPromises);
    setSelection(null);
    setPanel(null);
    setGraphRevision((revision) => revision + 1);
  }

  function showNewer(value: boolean) {
    newerShownNow.current = value;
    setNewerShown(value);
  }

  function currentTest(): TestState {
    return {
      question,
      multiplier,
      stress,
      testStage: !stress && testStage === "result" ? "choose" : testStage,
      failureType,
      failureValue,
    };
  }

  function restoreTest(test: TestState) {
    clearTest(test.testStage);
    setQuestion(test.question);
    setMultiplier(test.multiplier);
    setStress(test.stress);
    setFailureType(test.failureType);
    setFailureValue(test.failureValue);
  }

  function selectVersion(next: "original" | "variant" | "newer") {
    if (shown === next) return;
    invalidate("stress", "ship");
    if (shown === "newer" && next === version && beforeNewer) {
      showNewer(false);
      restoreTest(beforeNewer);
      setBeforeNewer(null);
      return;
    }
    setBeforeNewer(next === "newer" ? currentTest() : null);
    showNewer(next === "newer");
    if (next !== "newer") setVersion(next);
    clearTest();
    setFailureValue("");
    const nextGraph =
      next === "newer" ? newer?.graph : next === "original" ? original : variant?.graph;
    if (!nextGraph?.nodes.some((node) => node.zones?.length)) setFailureType("node");
  }

  const comparing = variant ? compareWith : "newer";

  function openFromComparison(id: string, next: "original" | "variant" | "newer") {
    selectVersion(next);
    setSelection((previous) => ({ id, revision: (previous?.revision ?? 0) + 1 }));
    setPanel("details");
  }

  function dropNewer() {
    invalidate("newer");
    setNewer(null);
    showNewer(false);
    setBeforeNewer(null);
    setNewerTerraform("");
    setAdopted(null);
  }

  /** Reads the newer files the way the start page reads Terraform; the design stays as it is. */
  function readNewer() {
    const files = newerTerraform;
    void post<Capture>(
      "newer",
      "/api/capture/terraform",
      { files: { "main.tf": files } },
      "",
      (data) => {
        const graph = { nodes: data.nodes, connections: data.connections };
        setNewer({ graph, warnings: data.warnings, terraform: files });
        setNewerRevision((revision) => revision + 1);
        setAdopted(null);
        if (newerShownNow.current) {
          invalidate("ship");
          clearTest();
          setFailureValue("");
          if (!graph.nodes.some((node) => node.zones?.length)) setFailureType("node");
          setSelection(null);
          setGraphRevision((revision) => revision + 1);
        }
      },
    );
  }

  function adoptNewer() {
    if (!newer) return;
    setAdopted({
      terraform,
      captureKind,
      captureMode,
      draft,
      description,
      proposal,
      steps,
      original,
      corrections,
      linkCorrections,
      history,
      warnings,
      variant,
      variantDescription,
      version,
      // The answer kept is the design's, never one about the newer files.
      test:
        shown !== "newer"
          ? currentTest()
          : (beforeNewer ?? {
              question,
              multiplier,
              stress: null,
              testStage: "choose",
              failureType: "node",
              failureValue: "",
            }),
      newer,
      newerTerraform,
    });
    invalidate("design", "newer", "morph", "stress", "ship");
    setTerraform(newer.terraform);
    setCaptureKind("terraform");
    setCaptureMode("auto");
    setDraft(newer.terraform);
    setProposal(null);
    setSteps([]);
    setDesignChange(null);
    setOriginal(newer.graph);
    resetCorrections();
    setWarnings(newer.warnings);
    setVariant(null);
    setVariantDescription("");
    setVersion("original");
    setNewer(null);
    showNewer(false);
    setBeforeNewer(null);
    setNewerTerraform("");
    clearTest();
    setFailureValue("");
    if (!newer.graph.nodes.some((node) => node.zones?.length)) setFailureType("node");
    setSelection(null);
    setGraphRevision((revision) => revision + 1);
    setAnnouncement(({ count }) => ({
      text: "The newer files are now your design.",
      count: count + 1,
    }));
  }

  function undoAdoptNewer() {
    if (!adopted) return;
    invalidate("design", "newer", "morph", "stress", "ship");
    setTerraform(adopted.terraform);
    setCaptureKind(adopted.captureKind);
    setCaptureMode(adopted.captureMode);
    setDraft(adopted.draft);
    setDescription(adopted.description);
    setProposal(adopted.proposal);
    setSteps(adopted.steps);
    setDesignChange(null);
    setOriginal(adopted.original);
    setCorrections(adopted.corrections);
    setLinkCorrections(adopted.linkCorrections);
    setHistory(adopted.history);
    setWarnings(adopted.warnings);
    setVariant(adopted.variant);
    setVariantDescription(adopted.variantDescription);
    setVersion(adopted.version);
    restoreTest(adopted.test);
    setNewer(adopted.newer);
    setNewerTerraform(adopted.newerTerraform);
    showNewer(false);
    setBeforeNewer(null);
    setNewerRevision((revision) => revision + 1);
    setAdopted(null);
    setSelection(null);
    setGraphRevision((revision) => revision + 1);
    setAnnouncement(({ count }) => ({
      text: "Undone. Your earlier design is back, and the newer files are compared with it.",
      count: count + 1,
    }));
  }

  function resetCorrections(next: Corrections = noCorrections, links: LinkCorrections = noLinks) {
    setCorrections(next);
    setLinkCorrections(links);
    setHistory(noHistory);
    setAnnouncement(({ count }) => ({ text: "", count }));
  }

  /** A correction makes the new version and earlier answers out of date, so they are removed. */
  function changeCorrections({ parts: next, links }: Edits, message: string) {
    const removed = [
      variant ? "The new version was removed; make it again from Change." : "",
      stress ? "Earlier test answers were cleared." : "",
    ].filter(Boolean);
    invalidate("design", "morph", "stress", "ship");
    setAdopted(null);
    setBeforeNewer(null);
    setDesignChange(null);
    setCorrections(next);
    setLinkCorrections(links);
    setVariant(null);
    setVariantDescription("");
    if (shown !== "original") setSelection(null);
    setVersion("original");
    showNewer(false);
    clearTest();
    setAnnouncement(({ count }) => ({ text: [message, ...removed].join(" "), count: count + 1 }));
  }

  const edits: Edits = { parts: corrections, links: linkCorrections };

  function correct(id: string, correction: Correction | null) {
    // Marks left out were not changed, so the marks of the earlier correction stay.
    const earlier = Object.hasOwn(corrections, id) ? corrections[id]?.marks : undefined;
    const kept =
      correction && !correction.marks && earlier ? { ...correction, marks: earlier } : correction;
    // Built from entries, so an ID such as "__proto__" stays a correction of its own.
    const next: Corrections = Object.fromEntries([
      ...Object.entries(corrections).filter(([key]) => key !== id),
      ...(kept ? [[id, kept] as const] : []),
    ]);
    const before = original?.nodes.find((node) => node.id === id);
    setHistory({ past: [...history.past, edits], future: [] });
    changeCorrections(
      { parts: next, links: linkCorrections },
      correction
        ? `Corrected ${correction.name}.`
        : `Correction undone. ${before?.name ?? "The part"} is as it was read.`,
    );
  }

  /** `id: null` adds a link. A correction that brings a link back as it was read is removed. */
  function correctLink(id: string | null, link: LinkCorrection | null, message: string) {
    if (!original) return;
    const key = id ?? newLinkId(original, linkCorrections);
    const before = original.connections.find((connection) => connection.id === key);
    const same =
      !!link &&
      !!before &&
      !link.removed &&
      before.source === link.source &&
      before.target === link.target &&
      linkKind(before) === link.kind;
    const next: LinkCorrections = Object.fromEntries([
      ...Object.entries(linkCorrections).filter(([other]) => other !== key),
      ...(link && !same ? [[key, link] as const] : []),
    ]);
    setHistory({ past: [...history.past, edits], future: [] });
    changeCorrections({ parts: corrections, links: next }, message);
  }

  function undo() {
    const previous = history.past.at(-1);
    if (!previous) return;
    setHistory({ past: history.past.slice(0, -1), future: [edits, ...history.future] });
    changeCorrections(previous, "Correction undone.");
  }

  function redo() {
    const next = history.future[0];
    if (!next) return;
    setHistory({ past: [...history.past, edits], future: history.future.slice(1) });
    changeCorrections(next, "Correction redone.");
  }

  // Ctrl+Z or Cmd+Z undoes a correction, with Shift or Y it is redone. Text fields keep their own.
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (
        !(event.ctrlKey || event.metaKey) ||
        event.altKey ||
        target?.closest("input, textarea, select, [contenteditable='true']")
      )
        return;
      const key = event.key.toLowerCase();
      if (key === "z" && !event.shiftKey && history.past.length) {
        event.preventDefault();
        undo();
      } else if (((key === "z" && event.shiftKey) || key === "y") && history.future.length) {
        event.preventDefault();
        redo();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const annotations: Record<string, NodeAnnotation> = Object.create(null);
  if (shown === "original" || (shown === "variant" && !variant)) {
    for (const node of original?.nodes ?? []) {
      if (Object.hasOwn(corrections, node.id)) annotations[node.id] = { reading: node };
    }
    // What the last change of the design added or changed, until the person does something else.
    if (comparison.result && designChange?.after === original) {
      for (const node of comparison.result.nodes.added) annotations[node.id] = { verdict: "added" };
      for (const id of changedParts(comparison.result))
        annotations[id] = { ...annotations[id], verdict: "changed" };
    }
  }
  if (variant && graph && shown !== "newer") {
    for (const entry of variant.report?.entries ?? []) {
      annotations[entry.node_id] = {
        ...annotations[entry.node_id],
        verdict: entry.goes_with ? "goes along" : entry.verdict.replaceAll("_", " "),
        differences: entry.goes_with ? [entry.goes_with] : entry.differences,
        originalKind: entry.original_kind,
        newKind: entry.new_kind,
        locationRequired: entry.location_required,
      };
    }
    for (const node of original?.nodes ?? []) {
      if (!annotations[node.id]?.verdict)
        annotations[node.id] = { ...annotations[node.id], verdict: "unchanged", differences: [] };
    }
    for (const part of variant.added ?? []) {
      annotations[part.node_id] = {
        verdict: "added",
        differences: [
          `Guards against: ${part.risk.replace(/^ASI\d+ /, "").toLowerCase()}.`,
          part.control,
        ],
      };
    }
  }
  const marksShown = showsMarks(panel) || (panel === "export" && marksInExport);
  const marked =
    testStage === "promises" && marksShown && !promiseDraft
      ? promises.find((promise) => promise.id === openPromise)
      : undefined;
  const markedAnswer = marked && promiseAnswers.answerOf(marked);
  const marks =
    graph &&
    marked &&
    markedAnswer &&
    !markedAnswer.old &&
    markedAnswer.verdict.answer !== "no_answer"
      ? promiseMarks(graph, marked, markedAnswer.verdict)
      : null;
  for (const { id, ...mark } of marks?.lines ?? [])
    annotations[id] = { ...annotations[id], ...mark };
  const summary = graph && stress && marksShown ? summarize(graph, stress) : null;
  const paths: HighlightPath[] = [];
  for (const line of summary?.groups.flatMap((group) => group.lines) ?? []) {
    if (!line.tag) continue;
    annotations[line.id] = {
      ...annotations[line.id],
      tag: line.tag,
      reason: line.reason,
      notes: line.notes,
    };
    paths.push({ path: line.path, tone: tagInfo[line.tag].tone });
  }
  const focusPath =
    summary && focusLine
      ? { path: focusLine.path, tone: focusLine.tag ? tagInfo[focusLine.tag].tone : "info" }
      : null;

  const blank = promiseDraft?.blank;
  const pickForPromise =
    panel === "test" && testStage === "promises" && blank
      ? (id: string) =>
          setPromiseDraft(
            (draft) =>
              draft &&
              (blank === "loss"
                ? { ...draft, loss: { type: "node", value: id }, blank: null }
                : togglePart(draft, blank, id)),
          )
      : undefined;

  function startOver(clearInput: boolean) {
    if (original && !window.confirm("Start again? Unsaved work will be lost.")) return;
    invalidate("design", "capture", "morph", "stress", "ship");
    dropNewer();
    setOriginal(null);
    setSystemName("");
    setProposal(null);
    setSteps([]);
    setDesignChange(null);
    resetCorrections();
    setVariant(null);
    clearTest("choose");
    setAllPromises(noPromises);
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
      <p className="visually-hidden" role="status">
        {announcement.text}
        {/* The same words again must still change the region, so a screen reader repeats them. */}
        {announcement.count % 2 ? "\u00a0" : ""}
      </p>
      {promiseAnswers.changed && !(panel === "test" && testStage === "promises") && (
        <div className="design-file-message promise-notice">
          <p role="status">{promiseAnswers.changed}</p>
          <button
            type="button"
            onClick={() => {
              clearTest("promises");
              setPanel("test");
            }}
          >
            Show promises
          </button>
          <button type="button" aria-label="Close message" onClick={promiseAnswers.seen}>
            <X size={18} aria-hidden="true" />
          </button>
        </div>
      )}
      <div className="design-file-controls">
        <DesignFiles
          ref={designFiles}
          design={{
            formatVersion: 1,
            terraform,
            captureKind,
            description,
            proposal,
            original,
            corrections,
            linkCorrections,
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
            promises,
          }}
          onOpen={openDesign}
        />
      </div>
      {!graph?.nodes.length && !newer && !adopted ? (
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
            <h1>What do you want to build?</h1>
            <p>
              Say it and get a design, or show the system you have. Then test it before you build.
            </p>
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
            An AI model in Azure makes designs and reads pictures and descriptions. Terraform is
            read without AI. Archmorph stores nothing.
          </p>
        </main>
      ) : (
        <Workspace
          panel={panel}
          onPanel={setPanel}
          hasVariant={!!variant}
          hasNewer={!!newer}
          version={shown}
          onVersion={(next) => {
            setSelection(null);
            selectVersion(next);
          }}
          warningCount={warnings.length + uncertain.length}
          hasDesign={!!proposal}
          brokenPromises={brokenPromises}
          onNew={() => startOver(true)}
          onOtherText={() => startOver(false)}
          onOpen={() => designFiles.current?.open()}
          onSave={() => designFiles.current?.save()}
          canUndo={history.past.length > 0}
          canRedo={history.future.length > 0}
          onUndo={undo}
          onRedo={redo}
          panelContent={
            <>
              {proposal && (
                <div hidden={panel !== "about" || shown !== "original"}>
                  <AboutDesign
                    key={graphRevision}
                    proposal={proposal}
                    onChange={changeDesign}
                    onCancel={() => invalidate("design")}
                    onBack={steps.length ? goBackToDesign : undefined}
                    backTo={steps.length ? stepName(steps[steps.length - 1] as Step) : undefined}
                    changes={
                      designChange && (
                        <DesignChanges
                          before={designChange.before}
                          after={designChange.after}
                          comparison={comparison}
                          onOpen={(id) => openFromComparison(id, "original")}
                        />
                      )
                    }
                    request={requests.design}
                    takesFocus={designReplaced}
                  />
                </div>
              )}
              {proposal && panel === "about" && shown !== "original" && (
                <section className="studio-step">
                  <h3>This is another version</h3>
                  <p>The proposal is about your original design. Show it to read or change it.</p>
                  <button type="button" onClick={() => selectVersion("original")}>
                    Show the original
                  </button>
                </section>
              )}
              <div hidden={panel !== "change"}>
                <MorphStep
                  original={corrected}
                  variant={variant}
                  catalog={catalog}
                  morphType={morphType}
                  cloud={cloud}
                  onMorphType={(value) => {
                    if (value !== morphType) invalidate("morph");
                    setMorphType(value);
                    // New agent parts belong next to the rest of the design.
                    if (value === "agent-ready" && value !== morphType && !variant?.added)
                      setCloud(mainCloud(corrected) ?? cloud);
                  }}
                  onCloud={(value) => {
                    if (value !== cloud) invalidate("morph");
                    setCloud(value);
                  }}
                  onMorph={morph}
                  request={requests.morph}
                />
              </div>
              {panel === "test" && testStage === "promises" && graph && (
                <PromisesStep
                  graph={graph}
                  catalog={catalog}
                  promises={promises}
                  onPromises={setPromises}
                  answers={promiseAnswers}
                  draft={promiseDraft}
                  onDraft={setPromiseDraft}
                  opened={openPromise}
                  onOpen={setOpenPromise}
                  canCorrect={shown === "original"}
                  onPart={(id) => {
                    setSelection((previous) => ({ id, revision: (previous?.revision ?? 0) + 1 }));
                    setPanel("details");
                  }}
                  onBack={() => {
                    setPromiseDraft(null);
                    clearTest("choose");
                  }}
                />
              )}
              <div hidden={panel !== "test" || testStage === "promises"}>
                <StressStep
                  graph={graph}
                  catalog={catalog}
                  stage={testStage}
                  question={question}
                  onChoose={(value) => {
                    clearTest("pick");
                    if (value !== question) {
                      setFailureType("node");
                      setFailureValue("");
                    }
                    setQuestion(value);
                  }}
                  onPromises={() => clearTest("promises")}
                  onBack={() => clearTest("choose")}
                  multiplier={multiplier}
                  onMultiplier={setMultiplier}
                  onPick={runStress}
                  onReceiver={(id) => runStress(id)}
                  onTryAnother={() => clearTest("pick")}
                  onClear={() => clearTest("choose")}
                  focus={focusLine?.id ?? null}
                  onFocusLine={(line) =>
                    setFocusLine((current) => (current?.id === line.id ? null : line))
                  }
                  stress={stress}
                  request={requests.stress}
                />
              </div>
              <div hidden={panel !== "export"}>
                <ReportStep
                  ready={!!reportGraph?.nodes.length}
                  forAgents={!!variant?.added}
                  target={reportCloud}
                  name={systemName}
                  onName={setSystemName}
                  onReport={runReport}
                  request={requests.report}
                />
                <PictureStep
                  graph={graph}
                  name={systemName.trim() || proposal?.notes.title || ""}
                  open={panel === "export"}
                />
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
                {panel === "compare" && corrected && (
                  <section className="studio-step" aria-labelledby="compare-versions-title">
                    <h3 id="compare-versions-title">Compare versions</h3>
                    <fieldset className="compare-choice">
                      <legend>Compare your design with</legend>
                      {variant && (
                        <label>
                          <input
                            type="radio"
                            name="compare-with"
                            checked={comparing === "variant"}
                            onChange={() => setCompareWith("variant")}
                          />
                          The new version made here
                        </label>
                      )}
                      <label>
                        <input
                          type="radio"
                          name="compare-with"
                          checked={comparing === "newer"}
                          onChange={() => setCompareWith("newer")}
                        />
                        Newer files
                      </label>
                    </fieldset>
                    {comparing === "variant" && variant ? (
                      <CompareDesigns
                        key={graphRevision}
                        original={corrected}
                        variant={variant.graph}
                        catalog={catalog}
                        onSelect={openFromComparison}
                      />
                    ) : (
                      <>
                        {captureKind !== "terraform" && (
                          <p>
                            Your design was not read from Terraform, so names may not match, and the
                            same parts may show as added and removed.
                          </p>
                        )}
                        <CaptureStep
                          terraformOnly
                          kind="terraform"
                          onKind={() => {}}
                          mode="terraform"
                          onMode={() => {}}
                          draft={newerTerraform}
                          onDraft={(value) => {
                            if (value !== newerTerraform) invalidate("newer");
                            setNewerTerraform(value);
                          }}
                          onChange={() => {}}
                          onDescription={() => {}}
                          file={null}
                          onFile={() => {}}
                          onCapture={readNewer}
                          onCancel={() => {
                            invalidate("newer");
                            setRequests((previous) => ({
                              ...previous,
                              newer: { loading: false, message: "Reading cancelled." },
                            }));
                          }}
                          warnings={[]}
                          graph={null}
                          request={requests.newer}
                        />
                        {newer && (
                          <>
                            <CompareDesigns
                              key={`newer-${newerRevision}`}
                              original={corrected}
                              variant={newer.graph}
                              catalog={catalog}
                              newerFiles
                              onSelect={(id, next) =>
                                openFromComparison(id, next === "variant" ? "newer" : next)
                              }
                            />
                            {newer.warnings.length > 0 && (
                              <div className="warnings">
                                <p>
                                  Some of the newer files were not read fully, so parts may show as
                                  removed:
                                </p>
                                <ul>
                                  {newer.warnings.map((warning) => (
                                    <li key={warning}>{warning}</li>
                                  ))}
                                </ul>
                              </div>
                            )}
                            <p>
                              Your design, its corrections and its test answers stay as they are
                              until you choose to use the newer files.
                            </p>
                            <button type="button" onClick={adoptNewer}>
                              Use the newer files from now on
                            </button>
                          </>
                        )}
                        {adopted && (
                          <div className="button-row">
                            <p>The newer files are now your design.</p>
                            <button type="button" onClick={undoAdoptNewer}>
                              Undo using the newer files
                            </button>
                          </div>
                        )}
                      </>
                    )}
                  </section>
                )}
              </div>
            </>
          }
        >
          {!graph?.nodes.length ? (
            <p className="graph-loading">
              {shown === "newer" ? "The newer files have no parts." : "This design has no parts."}
            </p>
          ) : (
            <CanvasBoundary onRetry={() => setGraphView(loadGraphView)}>
              <Suspense
                fallback={
                  <p className="graph-loading" role="status">
                    Loading your system…
                  </p>
                }
              >
                <GraphView
                  key={`${graphRevision}-${shown}-${selection?.revision ?? 0}`}
                  graph={graph}
                  annotations={annotations}
                  paths={marks?.lines.length ? marks.paths : summary ? paths : undefined}
                  focusPath={focusPath}
                  onPick={
                    panel === "test" && testStage === "pick" && graph
                      ? (id) => runStress(id)
                      : pickForPromise
                  }
                  initialSelectedId={selection?.id}
                  panelMode={
                    panel === "details" || panel === "list" || panel === "search" ? panel : "none"
                  }
                  onNodeSelect={(node) => setPanel(node ? "details" : null)}
                  onPanelClose={() => setPanel(null)}
                  onCatalog={setCatalog}
                  onCorrect={shown === "original" ? correct : undefined}
                  links={
                    shown === "original" && original
                      ? { reading: original.connections, corrections: linkCorrections }
                      : undefined
                  }
                  onCorrectLink={shown === "original" ? correctLink : undefined}
                  whole={panel === "export"}
                />
              </Suspense>
            </CanvasBoundary>
          )}
        </Workspace>
      )}
    </>
  );
}
