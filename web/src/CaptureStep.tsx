import { type ClipboardEvent, useEffect, useRef, useState } from "react";
import type { GraphData } from "./GraphView";
import { RequestMessage, type RequestState } from "./StudioSteps";
import "./CaptureStep.css";

export type CaptureKind = "terraform" | "diagram" | "description";

const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"];
const MAX_IMAGE_SIZE = 5 * 1024 * 1024;
const MAX_IMAGE_NAME = 255;

const webShopTerraform = `provider "aws" {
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

resource "azurerm_service_plan" "claims" {
  name = "claims-plan"
}
resource "azurerm_linux_web_app" "claims" {
  name = "claims-app"
  service_plan_id = azurerm_service_plan.claims.id
  storage_account = azurerm_storage_account.claims.id
  queue = azurerm_servicebus_queue.claims.id
}
resource "azurerm_storage_account" "claims" {
  name = "claimstorage"
}
resource "azurerm_servicebus_queue" "claims" {
  name = "claims"
}
`;

function detectKind(value: string, fallback: CaptureKind): CaptureKind {
  if (!value.trim()) return fallback;
  return /^\s*(?:terraform|provider|resource|module|data|variable|locals|output)\s*["{]/m.test(
    value,
  )
    ? "terraform"
    : "description";
}

export function CaptureStep({
  kind,
  onKind,
  terraform,
  onChange,
  description,
  onDescription,
  file,
  onFile,
  onCapture,
  onCancel,
  warnings,
  graph,
  request,
}: {
  kind: CaptureKind;
  onKind: (value: CaptureKind) => void;
  terraform: string;
  onChange: (value: string) => void;
  description: string;
  onDescription: (value: string) => void;
  file: File | null;
  onFile: (value: File | null) => void;
  onCapture: (terraform?: string) => void;
  onCancel: () => void;
  warnings: string[];
  graph: GraphData | null;
  request: RequestState;
}) {
  const [preview, setPreview] = useState("");
  const [fileError, setFileError] = useState("");
  const [mode, setMode] = useState<"auto" | CaptureKind>(
    kind === "terraform" && !terraform.trim() && !description.trim() ? "auto" : kind,
  );
  const lastSeenKind = useRef(kind);
  const expectedKind = useRef<CaptureKind | null>(null);

  useEffect(() => {
    if (kind === lastSeenKind.current) return;
    if (kind !== expectedKind.current) setMode(kind);
    expectedKind.current = null;
    lastSeenKind.current = kind;
  }, [kind]);

  useEffect(() => {
    if (!file) {
      setPreview("");
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const inputValue = kind === "description" ? description : terraform;
  const detectedKind = detectKind(inputValue, kind);
  const resolvedKind = mode === "auto" ? detectedKind : mode;

  function setKind(next: CaptureKind) {
    if (kind !== next) {
      expectedKind.current = next;
      onKind(next);
    }
  }

  function updateText(value: string) {
    // Keep the single editor's contents when auto-detection changes the active kind.
    onChange(value);
    onDescription(value);
    if (mode === "auto") setKind(detectKind(value, kind));
  }

  function captureExample(value: string) {
    updateText(value);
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
    setMode("diagram");
    setKind("diagram");
    onFile(selected);
  }

  function onPaste(event: ClipboardEvent<HTMLElement>) {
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
    setMode(value);
    if (value === "auto") {
      setKind(detectKind(inputValue, kind));
    } else {
      setKind(value);
    }
  }

  const uncertain =
    graph?.nodes.filter((node) => node.evidence.status === "inferred" || node.kind === "unknown") ??
    [];
  const canCapture =
    resolvedKind === "diagram"
      ? Boolean(file)
      : resolvedKind === "description"
        ? Boolean(inputValue.trim())
        : Boolean(inputValue.trim());

  return (
    <section
      className="studio-step capture-step"
      aria-labelledby="capture-title"
      aria-busy={request.loading}
      onPaste={onPaste}
    >
      <h3 className="capture-heading" id="capture-title">
        Start your architecture
      </h3>
      <fieldset
        className="capture-box"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          choose(event.dataTransfer.files);
        }}
      >
        <legend className="capture-visually-hidden">Architecture input</legend>
        <label className="capture-visually-hidden" htmlFor="capture-input">
          {resolvedKind === "description"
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
          aria-describedby="capture-detection capture-input-help"
          placeholder="Describe your system or paste Terraform…"
        />
        <div className="capture-meta">
          <p className="capture-detection" id="capture-detection" aria-live="polite">
            {mode === "auto"
              ? !inputValue.trim()
                ? "Type detected automatically"
                : resolvedKind === "terraform"
                  ? "Detected: Terraform"
                  : "Detected: Description"
              : `Using ${resolvedKind === "terraform" ? "Terraform" : resolvedKind} (override)`}
          </p>
          <div className="capture-override">
            <label htmlFor="capture-kind">Start from</label>
            <select
              id="capture-kind"
              value={mode}
              onChange={(event) => selectMode(event.target.value as "auto" | CaptureKind)}
            >
              <option value="auto">Automatic</option>
              <option value="terraform">Terraform</option>
              <option value="description">Description</option>
              <option value="diagram">Picture</option>
            </select>
          </div>
        </div>

        <div className="capture-toolbar">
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
            {file ? "Change picture" : "Add picture"}
          </label>
          <span className="capture-drop-hint">Choose, drop, or paste</span>
          {file && (
            <>
              <span className="capture-file-name">{file.name}</span>
              <button
                type="button"
                className="capture-remove-image"
                onClick={() => {
                  onFile(null);
                  setFileError("");
                  setMode("auto");
                  setKind(detectKind(inputValue, "terraform"));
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
            {request.loading ? "Reading…" : "Show my system"}
          </button>
          {request.loading && (
            <button type="button" onClick={onCancel}>
              Cancel capture
            </button>
          )}
        </div>
        {file && preview && (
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
        <p className="capture-help" id="capture-input-help">
          {resolvedKind === "description"
            ? "Descriptions are read by an AI model."
            : "Terraform is read without AI."}{" "}
          Remove secrets before submitting. Pictures are not saved with a design.
        </p>
      </fieldset>

      <div className="capture-examples">
        <span>Or start with an example</span>
        <div className="button-row">
          <button type="button" onClick={() => captureExample(webShopTerraform)}>
            Web shop · AWS
          </button>
          <button type="button" onClick={() => captureExample(eventPipelineTerraform)}>
            Event pipeline · GCP
          </button>
          <button type="button" onClick={() => captureExample(claimsTerraform)}>
            Claims system · Azure
          </button>
        </div>
      </div>

      <RequestMessage request={request} />
      {uncertain.length > 0 && (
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
