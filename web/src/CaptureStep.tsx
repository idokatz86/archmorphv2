import { ArrowRight, CircleAlert, ImagePlus } from "lucide-react";
import { type ClipboardEvent, useEffect, useState } from "react";
import type { GraphData } from "./graph";
import { RequestMessage, type RequestState } from "./StudioSteps";
import "./CaptureStep.css";

export type CaptureKind = "terraform" | "diagram" | "description" | "design";
export type CaptureMode = "auto" | CaptureKind;

const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"];
const MAX_IMAGE_SIZE = 5 * 1024 * 1024;
const MAX_IMAGE_NAME = 255;

const webShopTerraform = `provider "aws" {
  region = "us-east-1"
}

resource "aws_lb" "front_door" {}
resource "aws_ecs_service" "shop" {
  load_balancer = aws_lb.front_door.arn
  database = aws_db_instance.orders.id
  bucket = aws_s3_bucket.receipts.id
  queue = aws_sqs_queue.paid_orders.id
}
resource "aws_db_instance" "orders" {}
resource "aws_s3_bucket" "receipts" {}
resource "aws_sqs_queue" "paid_orders" {}
resource "aws_lambda_function" "send_receipt" {
  queue = aws_sqs_queue.paid_orders.id
}
`;

const eventPipelineTerraform = `provider "google" {
  project = "example-project"
  region  = "us-central1"
}

resource "google_pubsub_topic" "events" {
  name = "events"
}
resource "google_cloud_run_v2_service" "processor" {
  name = "event-processor"
  event_topic = google_pubsub_topic.events.id
}
resource "google_bigquery_dataset" "analytics" {
  dataset_id = "event_analytics"
  source_topic = google_pubsub_topic.events.id
}
`;

const claimsTerraform = `provider "azurerm" {
  features {}
}

resource "azurerm_service_plan" "app_plan" {
  name = "claims-plan"
}
resource "azurerm_linux_web_app" "claims_app" {
  name = "claims-app"
  service_plan_id = azurerm_service_plan.app_plan.id
  storage_account = azurerm_storage_account.claim_documents.id
  queue = azurerm_servicebus_queue.pending_claims.id
}
resource "azurerm_storage_account" "claim_documents" {
  name = "claimstorage"
}
resource "azurerm_servicebus_queue" "pending_claims" {
  name = "claims"
}
`;

const agentPlatformWish =
  "Design an agent platform on Azure that several teams share, with a private connection to our data centre.";

// A top-level Terraform block: its type, then quoted or bare labels, then "{" on the same line.
const TERRAFORM_BLOCK =
  /^[ \t\uFEFF]*(?:terraform|provider|resource|data|ephemeral|module|variable|locals|output|moved|import|removed|check)(?:[ \t]*"[^"\r\n]*"|[ \t]+[A-Za-z_][\w-]*)*[ \t]*\{/m;

// A text that begins as a wish, such as "Create an agent platform on Azure". English and Hebrew.
const WISH =
  /^[\s\W]*(?:(?:hi|hello|please|now|ok|can you|could you|would you|help me(?: to)?|let'?s)[\s,]+)*(?:create|design|build|make|generate|propose|suggest|recommend|plan|draw|sketch|set up|give me|show me how to|architect|i(?:'d| would)? (?:want|need|like)|we(?:'d| would)? (?:want|need|like))(?![\w-])|^\s*(?:בבקשה\s+)?(?:צור|תיצור|תצור|בנה|תבנה|תכנן|עצב|הצע|תציע|אני (?:רוצה|צריך|צריכה)|אנחנו (?:רוצים|צריכים))(?![\u0590-\u05ff])/i;

export function detectKind(value: string, fallback: CaptureKind): CaptureKind {
  if (!value.trim()) return fallback;
  if (TERRAFORM_BLOCK.test(value)) return "terraform";
  return WISH.test(value) ? "design" : "description";
}

/** Text that a person wrote in their own words, as a wish or as a description. */
export function isProse(kind: CaptureKind) {
  return kind === "description" || kind === "design";
}

export function CaptureStep({
  kind,
  onKind,
  draft,
  onDraft,
  mode,
  onMode,
  onChange,
  onDescription,
  file,
  onFile,
  onCapture,
  onCancel,
  warnings,
  graph,
  request,
  terraformOnly = false,
}: {
  kind: CaptureKind;
  onKind: (value: CaptureKind) => void;
  draft: string;
  onDraft: (value: string) => void;
  mode: CaptureMode;
  onMode: (value: CaptureMode) => void;
  onChange: (value: string) => void;
  onDescription: (value: string) => void;
  file: File | null;
  onFile: (value: File | null) => void;
  onCapture: (terraform?: string) => void;
  onCancel: () => void;
  warnings: string[];
  graph: GraphData | null;
  request: RequestState;
  /** Newer files of a design: Terraform only, with the same reading and limits. */
  terraformOnly?: boolean;
}) {
  const [preview, setPreview] = useState("");
  const [fileError, setFileError] = useState("");
  const [showChoices, setShowChoices] = useState(false);

  useEffect(() => {
    if (!file) {
      setPreview("");
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const inputValue = draft;
  const detectedKind = detectKind(inputValue, kind);
  const resolvedKind = terraformOnly ? "terraform" : mode === "auto" ? detectedKind : mode;

  function setKind(next: CaptureKind) {
    if (kind !== next) {
      onKind(next);
    }
  }

  function updateText(value: string) {
    onDraft(value);
    if (terraformOnly) {
      onChange(value);
      return;
    }
    const next = mode === "auto" ? detectKind(value, kind) : mode;
    if (next === "terraform") onChange(value);
    if (isProse(next)) onDescription(value);
    if (mode === "auto") setKind(next);
  }

  function captureExample(value: string) {
    onDraft(value);
    onMode("auto");
    setKind("terraform");
    onChange(value);
    onCapture(value);
  }

  function choose(files: File[] | FileList | null) {
    const selectedFiles = files ? Array.from(files) : [];
    if (selectedFiles.length === 0) return;
    const selected = selectedFiles[0];
    if (
      selectedFiles.length !== 1 ||
      !selected ||
      !IMAGE_TYPES.includes(selected.type) ||
      selected.size > MAX_IMAGE_SIZE ||
      selected.name.length > MAX_IMAGE_NAME
    ) {
      setFileError("Choose one PNG, JPEG or WebP image of at most 5 MB.");
      return;
    }
    setFileError("");
    onMode("diagram");
    setKind("diagram");
    onFile(selected);
  }

  function onPaste(event: ClipboardEvent<HTMLElement>) {
    if (terraformOnly) return;
    const images = Array.from(event.clipboardData.items)
      .filter((item) => item.type.startsWith("image/"))
      .map((item) => item.getAsFile())
      .filter((item): item is File => item !== null);
    if (images.length > 0) {
      event.preventDefault();
      choose(images);
    }
  }

  function selectMode(value: "auto" | CaptureKind) {
    onMode(value);
    const next = value === "auto" ? detectKind(inputValue, kind) : value;
    if (next === "terraform") onChange(inputValue);
    if (isProse(next)) onDescription(inputValue);
    setKind(next);
  }

  const uncertain =
    graph?.nodes.filter((node) => node.evidence.status === "inferred" || node.kind === "unknown") ??
    [];
  const canCapture =
    resolvedKind === "diagram"
      ? Boolean(file)
      : isProse(resolvedKind)
        ? Boolean(inputValue.trim()) && inputValue.length <= 20_000
        : Boolean(inputValue.trim());

  return (
    <section
      className="studio-step capture-step"
      aria-labelledby="capture-title"
      aria-busy={request.loading}
      onPaste={onPaste}
    >
      <h3 className="capture-heading" id="capture-title">
        {terraformOnly ? "Newer Terraform" : "Start your architecture"}
      </h3>
      <fieldset
        className="capture-box"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          if (!terraformOnly) choose(event.dataTransfer.files);
        }}
      >
        <legend className="capture-visually-hidden">Architecture input</legend>
        <label className="capture-visually-hidden" htmlFor="capture-input">
          {isProse(resolvedKind)
            ? "Description"
            : resolvedKind === "diagram"
              ? "Terraform or describe your system"
              : "Terraform"}
        </label>
        <textarea
          className="capture-input"
          id="capture-input"
          rows={2}
          value={inputValue}
          onChange={(event) => updateText(event.target.value)}
          aria-describedby={inputValue.trim() || file ? "capture-detection" : undefined}
          placeholder={
            terraformOnly
              ? "Paste the newer Terraform"
              : "Say what you want to build, describe what you have, paste Terraform, or drop a picture here"
          }
        />
        {(inputValue.trim() || file) && (
          <div className="capture-meta">
            <p className="capture-detection" id="capture-detection" aria-live="polite">
              {resolvedKind === "design"
                ? "Designing something new from this."
                : `Reading this as ${
                    resolvedKind === "terraform"
                      ? "Terraform"
                      : resolvedKind === "diagram"
                        ? "a picture"
                        : "a description of what you have"
                  }.`}{" "}
              Remove secrets first.{" "}
              {!terraformOnly && isProse(resolvedKind) && (
                <button
                  type="button"
                  className="capture-change"
                  onClick={() => selectMode(resolvedKind === "design" ? "description" : "design")}
                >
                  {resolvedKind === "design" ? "I already have this system" : "Design it for me"}
                </button>
              )}{" "}
              {!terraformOnly && (
                <button
                  type="button"
                  className="capture-change"
                  onClick={() => setShowChoices(!showChoices)}
                >
                  Change
                </button>
              )}
            </p>
            {showChoices && !terraformOnly && (
              <div className="capture-override">
                <label htmlFor="capture-kind">Start from</label>
                <select
                  id="capture-kind"
                  value={mode}
                  onChange={(event) => selectMode(event.target.value as "auto" | CaptureKind)}
                >
                  <option value="auto">Automatic</option>
                  <option value="terraform">Terraform</option>
                  <option value="description">Description of what you have</option>
                  <option value="design">Wish for something new</option>
                  <option value="diagram">Picture</option>
                </select>
              </div>
            )}
          </div>
        )}

        <div className="capture-toolbar">
          {!terraformOnly && (
            <>
              <input
                className="capture-visually-hidden"
                id="diagram"
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={(event) => {
                  choose(event.target.files);
                  event.target.value = "";
                }}
              />
              <label className="capture-picture" htmlFor="diagram">
                <ImagePlus size={18} aria-hidden="true" />
                {file ? "Change picture" : "Add a picture"}
              </label>
            </>
          )}
          {file && !terraformOnly && (
            <>
              <span className="capture-file-name">{file.name}</span>
              <button
                type="button"
                className="capture-remove-image"
                onClick={() => {
                  onFile(null);
                  setFileError("");
                  const next = detectKind(inputValue, "terraform");
                  onMode("auto");
                  if (isProse(next)) onDescription(inputValue);
                  else onChange(inputValue);
                  setKind(next);
                }}
              >
                Remove
              </button>
            </>
          )}
          <button
            type="button"
            className="capture-primary"
            onClick={() => onCapture()}
            disabled={!canCapture}
          >
            {request.loading
              ? resolvedKind === "design"
                ? "Designing…"
                : "Reading…"
              : terraformOnly
                ? "Compare newer files"
                : resolvedKind === "design"
                  ? "Design it"
                  : "Show my system"}
            <ArrowRight size={18} aria-hidden="true" />
          </button>
          {request.loading && (
            <button type="button" onClick={onCancel}>
              Cancel capture
            </button>
          )}
        </div>
        {file && preview && !terraformOnly && (
          <figure className="diagram-preview capture-preview">
            <img src={preview} alt="Selected architecture diagram" />
            <figcaption>{file.name}</figcaption>
          </figure>
        )}
        {fileError && (
          <p className="capture-error" role="alert">
            {fileError}
          </p>
        )}
        {isProse(resolvedKind) && inputValue.length > 20_000 && (
          <p className="capture-error" role="alert">
            Descriptions must be 20,000 characters or fewer.
          </p>
        )}
      </fieldset>

      {request.loading && resolvedKind === "design" && (
        <p className="capture-wait" role="status">
          Choosing the parts, the links and the safety measures. This takes up to a minute.
        </p>
      )}
      {request.error ? (
        <div className="capture-error capture-request-error" role="alert">
          <CircleAlert size={18} aria-hidden="true" />
          <div>
            {request.message.replace(/\bmain\.tf:(\d+):?/g, "Line $1:")}
            {request.requestId && (
              <details>
                <summary>Details</summary>
                Request ID: {request.requestId}
              </details>
            )}
          </div>
        </div>
      ) : (
        <RequestMessage request={request} />
      )}

      {!terraformOnly && (
        <div className="capture-examples">
          <div className="button-row">
            <button
              type="button"
              onClick={() => {
                onMode("auto");
                onDraft(agentPlatformWish);
                onDescription(agentPlatformWish);
                setKind("design");
              }}
            >
              Design an agent platform
            </button>
            <button type="button" onClick={() => captureExample(webShopTerraform)}>
              Web shop on AWS
            </button>
            <button type="button" onClick={() => captureExample(eventPipelineTerraform)}>
              Event pipeline on Google Cloud
            </button>
            <button type="button" onClick={() => captureExample(claimsTerraform)}>
              Claims system on Azure
            </button>
          </div>
        </div>
      )}

      {!terraformOnly && uncertain.length > 0 && (
        <div className="warnings">
          <h4>Check inferred or unknown components</h4>
          <ul>
            {uncertain.map((node) => (
              <li key={node.id}>
                {node.name}: {node.evidence.status}
                {node.kind === "unknown" ? ", unknown kind" : ""}
              </li>
            ))}
          </ul>
        </div>
      )}
      {!terraformOnly && warnings.length > 0 && (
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
