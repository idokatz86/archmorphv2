import { type ClipboardEvent, useEffect, useRef, useState } from "react";
import type { GraphData } from "./GraphView";
import type { RequestState } from "./StudioSteps";
import "./CaptureStep.css";

export type CaptureKind = "terraform" | "diagram" | "description";

const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"];
const MAX_IMAGE_SIZE = 5 * 1024 * 1024;
const MAX_IMAGE_NAME = 255;

const exampleTerraform = `provider "aws" {
  region = "us-east-1"
}

resource "aws_instance" "web" {}
resource "aws_db_instance" "orders" {}
`;

const serverlessTerraform = `provider "aws" {
  region = "us-east-1"
}

resource "aws_sqs_queue" "orders" {}
resource "aws_lambda_function" "fulfillment" {
  queue = aws_sqs_queue.orders.id
}
`;

const storageTerraform = `provider "aws" {
  region = "us-west-2"
}

resource "aws_s3_bucket" "uploads" {}
resource "aws_dynamodb_table" "sessions" {}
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
  onExample,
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
  onExample: () => void;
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
      <p className="eyebrow">01</p>
      <h3 id="capture-title">Capture</h3>
      <p className="capture-intro">
        Start with Terraform, a few words, or an architecture picture.
      </p>

      <label htmlFor="capture-kind">Input type</label>
      <select
        id="capture-kind"
        value={mode}
        onChange={(event) => selectMode(event.target.value as "auto" | CaptureKind)}
      >
        <option value="auto">Auto-detect</option>
        <option value="terraform">Terraform</option>
        <option value="description">Description</option>
        <option value="diagram">Diagram</option>
      </select>

      <label htmlFor="capture-input">
        {resolvedKind === "description" ? "Description" : "Terraform"}
      </label>
      <textarea
        className="capture-input"
        id="capture-input"
        rows={7}
        value={inputValue}
        onChange={(event) => updateText(event.target.value)}
        aria-describedby="capture-detection capture-input-help"
        placeholder="Paste Terraform or describe the parts of your system and how they connect…"
      />
      <p className="capture-detection" id="capture-detection" aria-live="polite">
        {mode === "auto"
          ? resolvedKind === "terraform"
            ? "Detected Terraform from a configuration block."
            : "No Terraform block found; treating this as a description."
          : `Using ${resolvedKind === "terraform" ? "Terraform" : resolvedKind} (override).`}
      </p>
      <p id="capture-input-help">
        {resolvedKind === "description"
          ? `${inputValue.length.toLocaleString()} characters. Your description is sent to an AI model and is not stored by Archmorph.`
          : "Terraform is read without AI. Content is sent to the server and not stored."}{" "}
        Remove secrets before submitting.
      </p>

      <div className="capture-examples">
        <span>Try an example</span>
        <div className="button-row">
          <button type="button" onClick={onExample}>
            Load example
          </button>
          <button type="button" onClick={() => captureExample(exampleTerraform)}>
            Capture three-tier example
          </button>
          <button type="button" onClick={() => captureExample(serverlessTerraform)}>
            Serverless orders
          </button>
          <button type="button" onClick={() => captureExample(storageTerraform)}>
            Storage and sessions
          </button>
        </div>
      </div>

      <section
        className="capture-drop"
        aria-label="Architecture image input"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          choose(event.dataTransfer.files);
        }}
      >
        <label htmlFor="diagram">Add an architecture image (PNG, JPEG or WebP, up to 5 MB)</label>
        <input
          id="diagram"
          type="file"
          accept="image/png,image/jpeg,image/webp"
          onChange={(event) => {
            choose(event.target.files);
            event.target.value = "";
          }}
        />
        <p>Drop an image here or paste one anywhere in this Capture panel.</p>
        {file && (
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
            Remove image
          </button>
        )}
      </section>
      {fileError && <p role="alert">{fileError}</p>}
      {file && preview && (
        <figure className="diagram-preview capture-preview">
          <img src={preview} alt="Selected architecture diagram" />
          <figcaption>{file.name}</figcaption>
        </figure>
      )}

      <p>
        Cancelling stops waiting for a response, but may not stop processing already started. A
        saved design keeps text and input kind, not the picture.
      </p>
      <div className="button-row capture-actions">
        <button
          type="button"
          className="capture-primary"
          onClick={onCapture}
          disabled={!canCapture}
        >
          {request.loading ? "Capture again" : "Capture"}{" "}
          {resolvedKind === "terraform"
            ? "Terraform"
            : resolvedKind === "diagram"
              ? "diagram"
              : "description"}
        </button>
        {request.loading && (
          <button type="button" onClick={onCancel}>
            Cancel capture
          </button>
        )}
      </div>
      {request.message && (
        <p className="request-message" role={request.error ? "alert" : "status"}>
          {request.message}
          {request.requestId && <> Request ID: {request.requestId}</>}
        </p>
      )}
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
