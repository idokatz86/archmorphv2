import { useState } from "react";
import { createRoot } from "react-dom/client";
import { type CaptureKind, CaptureStep } from "./CaptureStep";
import { type RequestState } from "./StudioSteps";
import "./App.css";

function Harness() {
  const [kind, setKind] = useState<CaptureKind>("terraform");
  const [terraform, setTerraform] = useState("");
  const [description, setDescription] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState("");
  const request: RequestState = { loading: false, message };
  return (
    <main className="page-shell">
      <header className="masthead">
        <p className="wordmark">Archmorph</p>
        <p className="release-status">In development</p>
      </header>
      <div className="workspace">
        <section className="studio">
          <div className="studio-steps">
            <CaptureStep
              kind={kind}
              onKind={setKind}
              terraform={terraform}
              onChange={(value) => {
                setTerraform(value);
                setDescription(value);
              }}
              onExample={() => setTerraform('resource "aws_instance" "web" {}')}
              description={description}
              onDescription={setDescription}
              file={file}
              onFile={setFile}
              onCapture={(value) => setMessage(value ? "Example capture started." : "Capture started.")}
              onCancel={() => setMessage("Capture cancelled.")}
              warnings={[]}
              graph={null}
              request={request}
            />
          </div>
        </section>
      </div>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<Harness />);
