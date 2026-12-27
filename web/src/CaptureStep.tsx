import { useEffect, useState } from "react";
import type { GraphData } from "./GraphView";
import { RequestMessage, type RequestState } from "./StudioSteps";

export type CaptureKind = "terraform" | "diagram" | "description";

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
  onCapture: () => void;
  onCancel: () => void;
  warnings: string[];
  graph: GraphData | null;
  request: RequestState;
}) {
  const [preview, setPreview] = useState("");
  const [fileError, setFileError] = useState("");
  useEffect(() => {
    if (!file) {
      setPreview("");
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function choose(files: FileList | null) {
    const selected = files?.[0];
    if (!selected) return;
    if (
      files.length !== 1 ||
      !["image/png", "image/jpeg", "image/webp"].includes(selected.type) ||
      selected.size > 5 * 1024 * 1024 ||
      selected.name.length > 255
    ) {
      onFile(null);
      setFileError("Choose one PNG, JPEG or WebP image of at most 5 MB.");
      return;
    }
    setFileError("");
    onFile(selected);
  }
  const uncertain =
    graph?.nodes.filter((node) => node.evidence.status === "inferred" || node.kind === "unknown") ??
    [];

  return (
    <section className="studio-step" aria-labelledby="capture-title">
      <p className="eyebrow">01</p>
      <h3 id="capture-title">Capture</h3>
      <label htmlFor="capture-kind">Start from</label>
      <select
        id="capture-kind"
        value={kind}
        onChange={(event) => onKind(event.target.value as CaptureKind)}
      >
        <option value="terraform">Terraform</option>
        <option value="diagram">Diagram</option>
        <option value="description">Description</option>
      </select>
      {kind === "terraform" && (
        <>
          <label htmlFor="terraform">Terraform</label>
          <textarea
            id="terraform"
            rows={6}
            value={terraform}
            onChange={(event) => onChange(event.target.value)}
          />
          <p>
            Terraform is read without AI. Content is sent to the server and not stored. Remove
            secrets before submitting.
          </p>
          <button type="button" onClick={onExample}>
            Load example
          </button>
        </>
      )}
      {kind === "diagram" && (
        <>
          <section
            className="diagram-drop"
            aria-label="Diagram drop area"
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault();
              choose(event.dataTransfer.files);
            }}
          >
            <label htmlFor="diagram">
              Choose or drop one PNG, JPEG or WebP image (maximum 5 MB)
            </label>
            <input
              id="diagram"
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={(event) => {
                choose(event.target.files);
                event.target.value = "";
              }}
            />
          </section>
          {fileError && <p role="alert">{fileError}</p>}
        </>
      )}
      {file && preview && (
        <figure className="diagram-preview">
          <img src={preview} alt="Selected architecture diagram" />
          <figcaption>{file.name}</figcaption>
        </figure>
      )}
      {kind === "description" && (
        <>
          <label htmlFor="description">Description</label>
          <textarea
            id="description"
            rows={6}
            maxLength={20000}
            value={description}
            onChange={(event) => onDescription(event.target.value)}
            aria-describedby="description-count"
          />
          <p id="description-count">{description.length} / 20,000 characters</p>
        </>
      )}
      {kind !== "terraform" && (
        <p>
          Content goes to an AI model in Azure and is not stored by Archmorph. Check the result.
          Remove secrets before submitting.
        </p>
      )}
      {kind !== "terraform" && (
        <p>
          Reading can take ten seconds or more. Cancelling stops waiting, but may not stop
          processing already started.
        </p>
      )}
      <p>A saved design includes the input kind and description text, but not the picture.</p>
      <div className="button-row">
        <button
          type="button"
          onClick={onCapture}
          disabled={
            kind === "diagram" ? !file : kind === "description" ? !description.trim() : false
          }
        >
          Capture{" "}
          {kind === "terraform" ? "Terraform" : kind === "diagram" ? "diagram" : "description"}
        </button>
        {request.loading && (
          <button type="button" onClick={onCancel}>
            Cancel capture
          </button>
        )}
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
