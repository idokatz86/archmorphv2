import { Bot, Download, ImageDown, Shuffle } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { changeSummary, cloudNames, readableName } from "./answers";
import type { AgentAccess, MorphResult } from "./DesignFiles";
import { type Catalog, type GraphData, PartProduct, productOf } from "./graph";
import { graphPicture, PictureError, pictureName } from "./picture";

export type Cloud = "aws" | "azure" | "gcp";
export type RequestState = {
  loading: boolean;
  message: string;
  requestId?: string;
  error?: boolean;
};
export type ShipResult = { files: Record<string, string>; message: string; validated: boolean };

export function RequestMessage({ request }: { request: RequestState }) {
  return request.message ? (
    <div className="request-message" role={request.error ? "alert" : "status"}>
      {request.message}
      {request.error && request.requestId && (
        <details>
          <summary>Details</summary>
          Request ID: {request.requestId}
        </details>
      )}
    </div>
  ) : null;
}

export function MorphStep({
  original,
  variant,
  catalog,
  morphType,
  cloud,
  onMorphType,
  onCloud,
  onMorph,
  request,
}: {
  original: GraphData | null;
  variant: MorphResult | null;
  catalog?: Catalog;
  morphType: "cloud" | "agent-ready";
  cloud: Cloud;
  onMorphType: (value: "cloud" | "agent-ready") => void;
  onCloud: (value: Cloud) => void;
  onMorph: (access?: AgentAccess) => void;
  request: RequestState;
}) {
  const summary = variant ? changeSummary(variant, cloud) : null;
  const nodes = new Map(variant?.graph.nodes.map((node) => [node.id, node]));
  const options = [
    {
      value: "cloud",
      title: "Move to another cloud",
      hint: "See what each part becomes",
      icon: Shuffle,
    },
    {
      value: "agent-ready",
      title: "Make it ready for AI agents",
      hint: "Add the parts agents need to act safely",
      icon: Bot,
    },
  ] as const;
  return (
    <section className="studio-step" aria-labelledby="morph-title">
      <h3 id="morph-title">Change your system</h3>
      {!original?.nodes.length && <p>Show your system first. It has no parts yet.</p>}
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          className="choice-card"
          aria-pressed={morphType === option.value}
          onClick={() => onMorphType(option.value)}
        >
          <span className="choice-tile tile-accent">
            <option.icon size={22} aria-hidden="true" />
          </span>
          <span className="choice-copy">
            <b>{option.title}</b>
            <small>{option.hint}</small>
          </span>
        </button>
      ))}
      <label htmlFor="cloud">{morphType === "cloud" ? "Cloud" : "Cloud for the new parts"}</label>
      <select id="cloud" value={cloud} onChange={(e) => onCloud(e.target.value as Cloud)}>
        <option value="aws">AWS</option>
        <option value="azure">Azure</option>
        <option value="gcp">Google Cloud</option>
      </select>
      <button
        className="primary-action"
        type="button"
        disabled={!original?.nodes.length}
        onClick={() => onMorph()}
      >
        Create new version
      </button>
      <RequestMessage request={request} />
      {summary && (
        <div className="change-summary">
          <h4 className="answer-sentence">{summary.sentence}</h4>
          {variant?.can_use && morphType === "agent-ready" && variant.cloud === cloud && (
            <AgentAccessForm
              key={JSON.stringify([variant.access, variant.can_use, variant.graph.nodes[0]])}
              variant={variant}
              catalog={catalog}
              onSave={onMorph}
              loading={request.loading}
            />
          )}
          {summary.groups.map((group) => (
            <section key={group.title} className="answer-group" aria-label={group.title}>
              <h4>{group.title}</h4>
              <ul className="answer-list">
                {group.lines.map((line) => (
                  <li key={line.key ?? line.id} className="answer-line">
                    <b>{line.name}</b>
                    <PartProduct node={nodes.get(line.id)} catalog={catalog} />
                    <span className="answer-reason">{line.reason}</span>
                    {line.notes.length > 0 && (
                      <ul>
                        {line.notes.map((note) => (
                          <li key={note}>{note}</li>
                        ))}
                      </ul>
                    )}
                    {line.sources && <Sources urls={line.sources} />}
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {summary.notes.map((note) => (
            <p key={note}>{note}</p>
          ))}
        </div>
      )}
    </section>
  );
}

/** Lets the person say which parts of their system the agents may use. */
export function AgentAccessForm({
  variant,
  catalog,
  onSave,
  loading,
}: {
  variant: MorphResult;
  catalog?: Catalog;
  onSave: (access: AgentAccess) => void;
  loading: boolean;
}) {
  const id = useId();
  const saved = variant.access ?? {};
  const [access, setAccess] = useState<AgentAccess>(saved);
  const canUse = new Set(variant.can_use);
  const parts = variant.graph.nodes.filter(
    (node) =>
      canUse.has(node.id) &&
      ["runs", "data", "messages"].includes(productOf(catalog, node)?.capability ?? ""),
  );
  const before = new Set(variant.already_reached);
  const reached = variant.graph.nodes
    .filter((node) => before.has(node.id))
    .map((node) => readableName(node.name));
  if (!parts.length && !reached.length) return null;
  const staysLinked = new Set(variant.stays_linked);
  const count = Object.keys(saved).length;
  return (
    <details className="agent-access" open={count > 0}>
      <summary>What may the agents use? {count ? `${count} of your parts` : "Choose"}</summary>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (!loading) onSave(access);
        }}
      >
        <p>
          {!parts.length
            ? "There is no part to choose here."
            : count
              ? `You let the agents use ${count} of your parts, through the agent gateway.`
              : "You have not let the agents use anything yet. Choose what they need, and no more."}
        </p>
        {reached.length > 0 && (
          <p>
            Links that were already there let them reach {reached.slice(0, 5).join(", ")}
            {reached.length > 5 ? ` and ${reached.length - 5} more` : ""} too.
          </p>
        )}
        <ul className="answer-list">
          {parts.map((node) => (
            <li key={node.id} className="answer-line">
              <label htmlFor={`${id}-${node.id}`}>{readableName(node.name)}</label>
              <PartProduct node={node} catalog={catalog} />
              <select
                id={`${id}-${node.id}`}
                value={access[node.id] ?? ""}
                onChange={(event) => {
                  const { [node.id]: _, ...rest } = access;
                  const value = event.target.value;
                  setAccess(
                    value === "read" || value === "write" ? { ...rest, [node.id]: value } : rest,
                  );
                }}
              >
                <option value="">
                  {staysLinked.has(node.id) ? "As in your design" : "Nothing"}
                </option>
                <option value="read">Read</option>
                <option value="write">Change, after a person approves</option>
              </select>
            </li>
          ))}
        </ul>
        {parts.length > 0 && (
          <button className="primary-action" type="submit" disabled={loading}>
            Save what agents may use
          </button>
        )}
      </form>
    </details>
  );
}

const publishers: [string, string][] = [
  ["aws.amazon.com", "AWS"],
  ["microsoft.com", "Microsoft"],
  ["google.com", "Google"],
  ["mariadb.com", "MariaDB"],
];

/** Links to the vendor pages behind the differences, such as "AWS 1, AWS 2, Google". */
export function Sources({ urls }: { urls: string[] }) {
  const byPublisher = new Map<string, string[]>();
  for (const url of urls) {
    const { hostname } = new URL(url);
    const match = publishers.find(([host]) => hostname === host || hostname.endsWith(`.${host}`));
    const name = match?.[1] ?? hostname;
    const pages = byPublisher.get(name);
    if (pages) pages.push(url);
    else byPublisher.set(name, [url]);
  }
  const links = [...byPublisher].flatMap(([name, pages]) =>
    pages.map((url, index) => ({ url, label: pages.length > 1 ? `${name} ${index + 1}` : name })),
  );
  return (
    <details className="answer-sources">
      <summary>Sources ({urls.length})</summary>
      {links.map(({ url, label }, index) => (
        <span key={url}>
          {index > 0 && ", "}
          <a href={url} target="_blank" rel="noreferrer">
            {label} <span className="visually-hidden">documentation, opens in a new tab</span>
          </a>
        </span>
      ))}
    </details>
  );
}

export function download(name: string, content: string | Blob, type = "text/plain") {
  const url = URL.createObjectURL(
    content instanceof Blob ? content : new Blob([content], { type: `${type};charset=utf-8` }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

const fileDescriptions: Record<string, string> = {
  "main.tf": "The parts, as Terraform",
  "versions.tf": "Terraform and provider versions",
  "decision.md": "What was decided and what is still open",
};

export function openDecisions(decisionRecord: string | undefined) {
  const section = decisionRecord
    ?.split(/(?=^## )/m)
    .find((part) => /^## Open decisions/.test(part));
  return section?.split("\n").filter((line) => line.startsWith("- TODO")).length ?? 0;
}

/** One file for the people who decide: the conclusion, the reasons and the sources. */
export function ReportStep({
  ready,
  forAgents,
  target,
  name,
  onName,
  onReport,
  request,
}: {
  ready: boolean;
  forAgents: boolean;
  target: string | undefined;
  name: string;
  onName: (name: string) => void;
  onReport: () => void;
  request: RequestState;
}) {
  return (
    <section className="studio-step" aria-labelledby="report-title">
      <h3 id="report-title">Decision report</h3>
      <p>
        One file to send to the people who decide. It says what stops, what is open to the internet
        {target ? `, what changes in ${cloudNames[target] ?? target}` : ""} and what is not known,
        with a source for each fact.
      </p>
      {forAgents ? (
        <p>It describes the version that is ready for AI agents.</p>
      ) : (
        !target && <p>To include a move to another cloud, create a new version first.</p>
      )}
      <label htmlFor="report-name">Name of the system</label>
      <input
        id="report-name"
        value={name}
        maxLength={100}
        placeholder="For example, Web shop"
        onChange={(event) => onName(event.target.value)}
      />
      <button
        className="primary-action"
        type="button"
        disabled={!ready || request.loading}
        onClick={onReport}
      >
        <Download size={18} aria-hidden="true" /> Download the report
      </button>
      <RequestMessage request={request} />
    </section>
  );
}

/** A PNG of the version that is shown, for a slide. It is made in the browser. */
export function PictureStep({
  graph,
  name,
  open,
}: {
  graph: GraphData | null;
  name: string;
  /** Whether Export is open, so that every part is shown. */
  open: boolean;
}) {
  const [request, setRequest] = useState<RequestState>({ loading: false, message: "" });
  const pending = useRef<AbortController | null>(null);
  // A picture that is still being made is of what was shown when it started. When the version or
  // the panel changes, a search may hide parts again, so it stops.
  // biome-ignore lint/correctness/useExhaustiveDependencies: stop when the graph or panel changes
  useEffect(() => () => pending.current?.abort(), [graph, open]);

  async function makePicture() {
    const controller = new AbortController();
    pending.current = controller;
    setRequest({ loading: true, message: "Making the picture…" });
    try {
      const canvas = document.querySelector(".graph-canvas");
      if (!canvas) throw new PictureError("The system is not shown yet.");
      const { blob, size } = await graphPicture(canvas, controller.signal);
      const file = pictureName(name);
      download(file, blob);
      // The name is isolated, so that a Hebrew name does not move ".png" in the sentence.
      const shown = `\u2068${file}\u2069`;
      const pixels = `${size.width} × ${size.height} pixels`;
      setRequest({
        loading: false,
        message: size.reduced
          ? `${shown} was downloaded. The system is very large, so the picture is scaled down to ${pixels}. Small text may be hard to read; zoom in on the slide or show a part of the system.`
          : `${shown} was downloaded, ${pixels}.`,
      });
    } catch (error) {
      if (controller.signal.aborted) {
        setRequest({
          loading: false,
          message:
            "The picture was stopped because what is shown changed. Nothing was downloaded; open Export and try again.",
        });
        return;
      }
      const reason =
        error instanceof PictureError ? error.message : "The browser could not make the picture.";
      setRequest({
        loading: false,
        error: true,
        message: `${reason} Nothing in your design was changed. Try again, or try another browser on a computer.`,
      });
    }
  }

  return (
    <section className="studio-step" aria-labelledby="picture-title">
      <h3 id="picture-title">Picture</h3>
      <p>
        A PNG of the version that is shown, with every part and line, for a slide. It is named after
        the system and made in your browser.
      </p>
      <button
        className="primary-action"
        type="button"
        disabled={!graph?.nodes.length || request.loading}
        onClick={() => void makePicture()}
      >
        <ImageDown size={18} aria-hidden="true" /> Download the picture
      </button>
      <RequestMessage request={request} />
    </section>
  );
}

export function ShipStep({
  graph,
  result,
  onShip,
  request,
}: {
  graph: GraphData | null;
  result: ShipResult | null;
  onShip: () => void;
  request: RequestState;
}) {
  const [copyMessage, setCopyMessage] = useState("");
  const open = openDecisions(result?.files["decision.md"]);

  return (
    <section className="studio-step" aria-labelledby="ship-title">
      <h3 id="ship-title">Files to build from</h3>
      <p>These files are a starting point to review, not ready to deploy.</p>
      {!graph?.nodes.length && <p>Show your system first. It has no parts yet.</p>}
      <button type="button" disabled={!graph?.nodes.length} onClick={onShip}>
        {result ? "Create the files again" : "Create files"}
      </button>
      <RequestMessage request={request} />
      {result && (
        <div className="ship-result">
          <p>{result.message}</p>
          <p className="answer-sentence">
            {open
              ? `${open} ${open === 1 ? "decision is" : "decisions are"} open.`
              : "No decisions are open."}{" "}
            {open > 0 && "They are listed in decision.md."}
          </p>
          <button
            className="primary-action"
            type="button"
            onClick={() => {
              for (const [name, content] of Object.entries(result.files)) download(name, content);
            }}
          >
            <Download size={18} aria-hidden="true" /> Download all
          </button>
          <p role="status">{copyMessage}</p>
          {Object.entries(result.files).map(([name, content]) => (
            <details key={name} className="export-file">
              <summary>
                {name}
                {fileDescriptions[name] && <small> — {fileDescriptions[name]}</small>}
              </summary>
              <div className="button-row">
                <button
                  type="button"
                  onClick={() => {
                    if (!navigator.clipboard) {
                      setCopyMessage(`Could not copy ${name}.`);
                      return;
                    }
                    void navigator.clipboard.writeText(content).then(
                      () => setCopyMessage(`Copied ${name}.`),
                      () => setCopyMessage(`Could not copy ${name}.`),
                    );
                  }}
                >
                  Copy {name}
                </button>
                <button type="button" onClick={() => download(name, content)}>
                  Download {name}
                </button>
              </div>
              <pre>
                <code>{content}</code>
              </pre>
            </details>
          ))}
        </div>
      )}
    </section>
  );
}
