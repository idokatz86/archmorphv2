import { X } from "lucide-react";
import { type Ref, useEffect, useImperativeHandle, useRef, useState } from "react";
import { isProposal, type Proposal } from "./AboutDesign";
import type { CaptureKind } from "./CaptureStep";
import {
  type Corrections,
  type GraphData,
  isCorrections,
  isGraph,
  isLinkCorrections,
  type LinkCorrections,
} from "./graph";
import { isPromises, type PromiseItem } from "./promises";
import type { Question } from "./StressStep";
import type { Cloud } from "./StudioSteps";

type MorphEntry = {
  node_id: string;
  original_kind: string;
  new_kind: string;
  verdict: string;
  differences: string[];
  location_required: boolean;
  settings_to_set?: string[];
  goes_with?: string | null;
};

/** What agents may do with a part, by part ID. */
export type AgentAccess = Record<string, "read" | "write">;

export type MorphResult = {
  graph: GraphData;
  report?: { entries: MorphEntry[] };
  added?: { node_id: string; risk: string; control: string }[];
  /** What agents need that no part of its own was added for. Older designs have none. */
  covered?: { part: string; name: string; node_id: string; reason: string }[];
  /** The parts that agents can be given access to. */
  can_use?: string[];
  /** The parts that agents reach through links that were there before. */
  already_reached?: string[];
  /** The parts that agents would still reach if the person chose nothing. */
  stays_linked?: string[];
  /** What the person let the agents do in this version. */
  access?: AgentAccess;
  /** The cloud chosen when this version was made. */
  cloud?: Cloud;
};

export type Design = {
  formatVersion: 1;
  terraform: string;
  captureKind?: CaptureKind;
  description?: string;
  /** What was asked for and assumed, when the app designed this. */
  proposal?: Proposal | null;
  original: GraphData | null;
  /** The person's corrections on top of the original reading. Older designs have none. */
  corrections?: Corrections;
  /** The person's corrections of links, by link ID. Older designs have none. */
  linkCorrections?: LinkCorrections;
  warnings: string[];
  variant: MorphResult | null;
  variantDescription: string;
  version: "original" | "variant";
  cloud: Cloud;
  morphType: "cloud" | "agent-ready";
  question?: Question;
  multiplier?: string;
  failureType: "node" | "zone" | "region";
  failureValue: string;
  /** What must always be true. Older designs have none. */
  promises?: PromiseItem[];
};

const maxFileSize = 5 * 1024 * 1024;
const noticeTime = 5000;

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const strings = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((item) => typeof item === "string");
/** A saved design can come from someone else, so only ordinary web links are followed. */
const isHttps = (url: string) => URL.canParse(url) && new URL(url).protocol === "https:";

/** True when nothing was saved, or a list of records that have these texts. */
function recordsOf(value: unknown, texts: string[]) {
  return (
    value === undefined ||
    (Array.isArray(value) &&
      value.every(
        (item) => isRecord(item) && texts.every((text) => typeof item[text] === "string"),
      ))
  );
}

function isMorph(value: unknown): value is MorphResult {
  if (!isRecord(value) || !isGraph(value.graph)) return false;
  if (value.cloud !== undefined && !["aws", "azure", "gcp"].includes(value.cloud as string))
    return false;
  if (
    value.report !== undefined &&
    (!isRecord(value.report) ||
      !Array.isArray(value.report.entries) ||
      !value.report.entries.every(
        (entry: unknown) =>
          isRecord(entry) &&
          typeof entry.node_id === "string" &&
          typeof entry.original_kind === "string" &&
          typeof entry.new_kind === "string" &&
          typeof entry.verdict === "string" &&
          strings(entry.differences) &&
          typeof entry.location_required === "boolean" &&
          (entry.goes_with === undefined ||
            entry.goes_with === null ||
            typeof entry.goes_with === "string") &&
          (entry.sources === undefined ||
            (strings(entry.sources) &&
              entry.sources.length <= 50 &&
              entry.sources.every(isHttps))) &&
          (entry.settings_to_set === undefined || strings(entry.settings_to_set)),
      ))
  )
    return false;
  return (
    recordsOf(value.added, ["node_id", "risk", "control"]) &&
    recordsOf(value.covered, ["part", "name", "node_id", "reason"]) &&
    (value.can_use === undefined || strings(value.can_use)) &&
    (value.already_reached === undefined || strings(value.already_reached)) &&
    (value.stays_linked === undefined || strings(value.stays_linked)) &&
    (value.access === undefined ||
      (isRecord(value.access) &&
        Object.values(value.access).every((item) => item === "read" || item === "write")))
  );
}

function isDesign(value: unknown): value is Design {
  return (
    isRecord(value) &&
    value.formatVersion === 1 &&
    typeof value.terraform === "string" &&
    (value.captureKind === undefined ||
      value.captureKind === "terraform" ||
      value.captureKind === "diagram" ||
      value.captureKind === "description" ||
      value.captureKind === "design") &&
    (value.proposal === undefined || value.proposal === null || isProposal(value.proposal)) &&
    (value.description === undefined || typeof value.description === "string") &&
    (value.original === null || isGraph(value.original)) &&
    (value.corrections === undefined ||
      isCorrections(value.corrections, value.original as GraphData | null)) &&
    (value.linkCorrections === undefined ||
      isLinkCorrections(value.linkCorrections, value.original as GraphData | null)) &&
    strings(value.warnings) &&
    (value.variant === null || (value.original !== null && isMorph(value.variant))) &&
    typeof value.variantDescription === "string" &&
    (value.version === "original" || (value.version === "variant" && value.variant !== null)) &&
    (value.cloud === "aws" || value.cloud === "azure" || value.cloud === "gcp") &&
    (value.morphType === "cloud" || value.morphType === "agent-ready") &&
    (value.question === undefined ||
      value.question === "failure" ||
      value.question === "compromise" ||
      value.question === "traffic") &&
    (value.multiplier === undefined || typeof value.multiplier === "string") &&
    (value.question === undefined ||
      value.question === "failure" ||
      value.failureType === "node") &&
    (value.failureType === "node" ||
      value.failureType === "zone" ||
      value.failureType === "region") &&
    typeof value.failureValue === "string" &&
    (value.promises === undefined || isPromises(value.promises))
  );
}

export function DesignFiles({
  design,
  onOpen,
  ref,
}: {
  design: Design;
  onOpen: (design: Design) => void;
  ref?: Ref<{ save: () => void; open: () => void }>;
}) {
  const serialized = JSON.stringify(design);
  const saved = useRef(serialized);
  const latest = useRef(serialized);
  const sequence = useRef(0);
  latest.current = serialized;
  const [notice, setNotice] = useState<{ text: string; error: boolean } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useImperativeHandle(ref, () => ({ save, open: () => fileInput.current?.click() }));

  // Confirmations close themselves; errors stay until closed or replaced.
  useEffect(() => {
    if (!notice || notice.error) return;
    const timer = window.setTimeout(() => setNotice(null), noticeTime);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const fail = (text: string) => setNotice({ text, error: true });

  function save() {
    const blob = new Blob([serialized], { type: "application/json" });
    if (blob.size > maxFileSize) {
      fail("This design is larger than 5 MB and cannot be saved. Reduce its size and try again.");
      return;
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "archmorph-design.json";
    link.click();
    URL.revokeObjectURL(url);
    saved.current = serialized;
    setNotice({ text: "Design downloaded.", error: false });
  }

  async function open(file: File | undefined) {
    if (!file) return;
    const current = ++sequence.current;
    if (file.size > maxFileSize) {
      fail("This file is larger than 5 MB.");
      return;
    }
    if (
      latest.current !== saved.current &&
      !window.confirm("Discard unsaved work and open this design?")
    )
      return;
    const before = latest.current;
    try {
      const data: unknown = JSON.parse(await file.text());
      if (current !== sequence.current) return;
      if (latest.current !== before) {
        fail("Your work changed while opening the file. Try again.");
      } else if (!isRecord(data) || data.formatVersion !== 1) {
        fail("Unsupported design format version.");
      } else if (!isDesign(data)) {
        fail("This design contains invalid data or an invalid system.");
      } else {
        saved.current = JSON.stringify({
          formatVersion: data.formatVersion,
          terraform: data.terraform,
          captureKind: data.captureKind ?? "terraform",
          description: data.description ?? "",
          proposal: data.proposal ?? null,
          original: data.original,
          corrections: data.corrections ?? {},
          linkCorrections: data.linkCorrections ?? {},
          warnings: data.warnings,
          variant: data.variant,
          variantDescription: data.variantDescription,
          version: data.version,
          cloud: data.cloud,
          morphType: data.morphType,
          question: data.question ?? "failure",
          multiplier: data.multiplier ?? "2",
          failureType: data.failureType,
          failureValue: data.failureValue,
          promises: data.promises ?? [],
        });
        onOpen(data);
        setNotice({ text: "Design opened.", error: false });
      }
    } catch {
      if (current === sequence.current) fail("Could not read the file as valid JSON.");
    }
  }

  return (
    <section className="studio-step" aria-labelledby="design-files-title">
      <h3 id="design-files-title">Design file</h3>
      <p>
        The saved file contains your input kind, Terraform and description text, but not the
        picture. Keep it somewhere safe.
      </p>
      <div className="button-row">
        <button type="button" onClick={save}>
          Save design
        </button>
        <label className="open-design">
          Open design
          <input
            ref={fileInput}
            type="file"
            accept=".json,application/json"
            onChange={(event) => {
              void open(event.target.files?.[0]);
              event.target.value = "";
            }}
          />
        </label>
      </div>
      {notice && (
        <div className="design-file-message">
          <p role={notice.error ? "alert" : "status"}>{notice.text}</p>
          <button type="button" aria-label="Close message" onClick={() => setNotice(null)}>
            <X size={18} aria-hidden="true" />
          </button>
        </div>
      )}
    </section>
  );
}
