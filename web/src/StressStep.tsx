import {
  BadgeCheck,
  ChevronLeft,
  ChevronRight,
  FlaskConical,
  Gauge,
  ShieldAlert,
  Unplug,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  type Answer,
  type FailureType,
  type Line,
  namer,
  type Question,
  type Summary,
  summarize,
  tagIcons,
  tagInfo,
  toneIcons,
} from "./answers";
import { type Catalog, type GraphData, type GraphNode, markWords, PartProduct } from "./graph";
import { RequestMessage, type RequestState } from "./StudioSteps";

export type { Answer, Question } from "./answers";
export type TestStage = "choose" | "promises" | "pick" | "result";

const choices = [
  {
    question: "failure",
    title: "What stops if something fails?",
    hint: "Pick a part, a zone or a region",
    icon: Unplug,
    tone: "bad",
  },
  {
    question: "compromise",
    title: "What could an attacker reach?",
    hint: "Start from the part they took over",
    icon: ShieldAlert,
    tone: "message",
  },
  {
    question: "traffic",
    title: "What if traffic grows?",
    hint: "See which parts will not keep up",
    icon: Gauge,
    tone: "warn",
  },
] as const;

export function validMultiplier(value: string) {
  const number = Number(value);
  return value.trim() !== "" && Number.isFinite(number) && number > 1 && number <= 1000;
}

function Item({
  line,
  node,
  catalog,
  active,
  onFocusLine,
}: {
  line: Line;
  node?: GraphNode;
  catalog?: Catalog;
  active: boolean;
  onFocusLine: (line: Line) => void;
}) {
  const tone = line.tag ? tagInfo[line.tag].tone : "info";
  const Icon = line.tag === "unreachable" ? tagIcons.unreachable : toneIcons[tone];
  return (
    <li>
      <button
        type="button"
        className={`answer-item${active ? " on" : ""}`}
        aria-pressed={active}
        onClick={() => onFocusLine(line)}
      >
        <span className={`answer-dot dot-${tone}`}>
          <Icon size={16} aria-hidden="true" />
        </span>
        <span>
          <b>{line.name}</b>
          <PartProduct node={node} catalog={catalog} />
          <span className="answer-reason">{line.reason}</span>
          {!!line.marks?.length && (
            <span className="answer-note">
              Marked: {line.marks.map((mark) => markWords[mark]).join(", ")}
            </span>
          )}
          {line.notes.map((note) => (
            <span key={note} className="answer-note">
              {note}
            </span>
          ))}
        </span>
      </button>
    </li>
  );
}

export function AnswerView({
  summary,
  graph,
  catalog,
  focus,
  onFocusLine,
  onReceiver,
}: {
  summary: Summary;
  graph?: GraphData | null;
  catalog?: Catalog;
  focus: string | null;
  onFocusLine: (line: Line) => void;
  onReceiver: (id: string) => void;
}) {
  const nodes = new Map(graph?.nodes.map((node) => [node.id, node]));
  return (
    <>
      {summary.bar && (
        <div className="answer-count" aria-hidden="true">
          {summary.bar.map((piece, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: the pieces are a fixed picture
            <i key={index} className={`count-${piece}`} />
          ))}
        </div>
      )}
      {summary.groups.map((group) => (
        <section key={group.title} className="answer-group" aria-label={group.title}>
          <h4>{group.title}</h4>
          <ul className="answer-list">
            {group.lines.map((line) => (
              <Item
                key={line.id}
                line={line}
                node={nodes.get(line.id)}
                catalog={catalog}
                active={focus === line.id}
                onFocusLine={onFocusLine}
              />
            ))}
          </ul>
        </section>
      ))}
      {summary.receivers.length > 0 && (
        <section className="answer-group" aria-label="May also receive this traffic">
          <h4>May also receive this traffic</h4>
          <ul className="answer-list">
            {summary.receivers.map((receiver) => (
              <li key={receiver.id} className="answer-receiver">
                <span>
                  <b>{receiver.name}</b>
                  <PartProduct node={nodes.get(receiver.id)} catalog={catalog} />
                  <span className="answer-reason">{receiver.reason}</span>
                  {receiver.notes.map((note) => (
                    <span key={note} className="answer-note">
                      {note}
                    </span>
                  ))}
                </span>
                <button
                  type="button"
                  aria-label={`Test from ${receiver.name}`}
                  onClick={() => onReceiver(receiver.id)}
                >
                  Test from here
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

export function StressStep({
  graph,
  catalog,
  stage,
  question,
  onChoose,
  onPromises,
  onBack,
  multiplier,
  onMultiplier,
  onPick,
  onReceiver,
  onTryAnother,
  onClear,
  focus,
  onFocusLine,
  stress,
  request,
}: {
  graph: GraphData | null;
  catalog?: Catalog;
  stage: TestStage;
  question: Question;
  onChoose: (value: Question) => void;
  /** Opens what must always be true. */
  onPromises: () => void;
  onBack: () => void;
  multiplier: string;
  onMultiplier: (value: string) => void;
  onPick: (value: string, type: FailureType) => void;
  onReceiver: (id: string) => void;
  onTryAnother: () => void;
  onClear: () => void;
  focus: string | null;
  onFocusLine: (line: Line) => void;
  stress: Answer | null;
  request: RequestState;
}) {
  const name = namer(graph);
  const parts = [...(graph?.nodes ?? [])].sort((a, b) => name(a.id).localeCompare(name(b.id)));
  const zones = [...new Set(graph?.nodes.flatMap((node) => node.zones ?? []))].sort();
  const regions = [
    ...new Set(graph?.nodes.flatMap((node) => (node.region ? [node.region] : []))),
  ].sort();
  const choice = choices.find((item) => item.question === question) ?? choices[0];
  const summary = graph && stress ? summarize(graph, stress) : null;
  const canPick = question !== "traffic" || validMultiplier(multiplier);
  // Typing a preset value such as 10 keeps it in the field instead of clearing it.
  const [typing, setTyping] = useState(false);
  const custom = typing || !["2", "5", "10"].includes(multiplier);
  const titleRef = useRef<HTMLHeadingElement & HTMLParagraphElement>(null);
  const shownStage = useRef(stage);
  useEffect(() => {
    if (shownStage.current === stage) return;
    shownStage.current = stage;
    titleRef.current?.focus();
  }, [stage]);

  if (stage === "choose") {
    return (
      <section className="studio-step stress-step" aria-labelledby="stress-title">
        <h3 id="stress-title" ref={titleRef} tabIndex={-1}>
          What do you want to know?
        </h3>
        {!graph?.nodes.length && <p>Show your system first. It has no parts yet.</p>}
        <button
          type="button"
          className="choice-card"
          disabled={!graph?.nodes.length}
          onClick={onPromises}
        >
          <span className="choice-tile tile-accent">
            <BadgeCheck size={22} aria-hidden="true" />
          </span>
          <span className="choice-copy">
            <b>Promises</b>
            <small>Say what must always be true, and see if it is</small>
          </span>
          <ChevronRight className="choice-end" size={20} aria-hidden="true" />
        </button>
        {choices.map((item) => (
          <button
            key={item.question}
            type="button"
            className="choice-card"
            disabled={!graph?.nodes.length}
            onClick={() => onChoose(item.question)}
          >
            <span className={`choice-tile tile-${item.tone}`}>
              <item.icon size={22} aria-hidden="true" />
            </span>
            <span className="choice-copy">
              <b>{item.title}</b>
              <small>{item.hint}</small>
            </span>
            <ChevronRight className="choice-end" size={20} aria-hidden="true" />
          </button>
        ))}
      </section>
    );
  }

  if (stage === "pick") {
    return (
      <section className="studio-step stress-step" aria-labelledby="stress-title">
        <button type="button" className="back-action" onClick={onBack}>
          <ChevronLeft size={18} aria-hidden="true" /> Other questions
        </button>
        <h3 id="stress-title" ref={titleRef} tabIndex={-1}>
          {choice.title}
        </h3>
        {question === "traffic" && (
          <fieldset className="multiplier-choice">
            <legend>How much more traffic?</legend>
            <div className="button-row">
              {["2", "5", "10"].map((value) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={!custom && multiplier === value}
                  onClick={() => {
                    setTyping(false);
                    onMultiplier(value);
                  }}
                >
                  {value} times
                </button>
              ))}
            </div>
            <label htmlFor="multiplier">Your own number</label>
            <input
              id="multiplier"
              type="number"
              min="1.01"
              max="1000"
              step="any"
              value={custom ? multiplier : ""}
              aria-describedby="multiplier-hint"
              onChange={(event) => {
                setTyping(true);
                onMultiplier(event.target.value);
              }}
            />
            <p id="multiplier-hint" role={canPick ? undefined : "alert"}>
              {canPick
                ? "Greater than 1 and at most 1,000."
                : "Choose a number greater than 1 and at most 1,000."}
            </p>
          </fieldset>
        )}
        <p>
          {question === "compromise"
            ? "Click the part they took over on the canvas, or choose it here."
            : question === "traffic"
              ? "Click the part where the traffic arrives, or choose it here."
              : "Click a part on the canvas, or choose one here."}{" "}
          The test runs at once.
        </p>
        <ul className="pick-list" aria-label="Parts">
          {parts.map((node) => (
            <li key={node.id}>
              <button type="button" disabled={!canPick} onClick={() => onPick(node.id, "node")}>
                {name(node.id)}
              </button>
            </li>
          ))}
        </ul>
        {question === "failure" && zones.length > 0 && (
          <>
            <h4>Or a zone</h4>
            <ul className="pick-list" aria-label="Zones">
              {zones.map((zone) => (
                <li key={zone}>
                  <button type="button" onClick={() => onPick(zone, "zone")}>
                    Zone {zone}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        {question === "failure" && regions.length > 0 && (
          <>
            <h4>Or a region</h4>
            <ul className="pick-list" aria-label="Regions">
              {regions.map((region) => (
                <li key={region}>
                  <button type="button" onClick={() => onPick(region, "region")}>
                    Region {region}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    );
  }

  return (
    <section className="studio-step stress-step" aria-labelledby="stress-title">
      <p className="answer-kick" id="stress-title" ref={titleRef} tabIndex={-1}>
        <FlaskConical size={16} aria-hidden="true" /> {summary?.title ?? choice.title}
      </p>
      <RequestMessage request={request} />
      {/* The answer's sentence is announced once, before the list is read. */}
      <div role="status">{summary && <h3 className="answer-sentence">{summary.sentence}</h3>}</div>
      {summary && (
        <AnswerView
          summary={summary}
          graph={graph}
          catalog={catalog}
          focus={focus}
          onFocusLine={onFocusLine}
          onReceiver={onReceiver}
        />
      )}
      <div className="button-row">
        <button type="button" onClick={onTryAnother}>
          Try another part
        </button>
        <button type="button" onClick={onClear}>
          Clear
        </button>
      </div>
      {summary && (
        <details className="answer-limits">
          <summary>What this does not check</summary>
          {summary.limits.map((limit) => (
            <p key={limit}>{limit}</p>
          ))}
        </details>
      )}
    </section>
  );
}
