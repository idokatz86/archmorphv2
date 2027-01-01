import { Check, ChevronLeft, ChevronRight, CircleHelp, CircleX, Plus } from "lucide-react";
import { Fragment, useEffect, useId, useRef, useState } from "react";
import { namer, plural } from "./answers";
import { type Catalog, type GraphData, markIcons, markNames } from "./graph";
import {
  type Blank,
  blanksOf,
  blankWords,
  canMark,
  chooseMark,
  type Draft,
  draftOf,
  emptyBlank,
  gapsOf,
  goneParts,
  idsOf,
  kinds,
  type Loss,
  lossChoices,
  lossWords,
  markOf,
  markPhrases,
  maxPromises,
  newPromiseId,
  type PartBlank,
  type PromiseItem,
  type PromiseKind,
  promiseFrom,
  promiseSentence,
  samePromise,
  sentences,
  suggestPromises,
  takenParts,
  togglePart,
  type Verdict,
  waySteps,
  wordsBetween,
} from "./promises";
import type { PromiseAnswers } from "./usePromises";

const verdictWords = {
  holds: { label: "Holds", tone: "good", icon: Check },
  broken: { label: "Broken", tone: "bad", icon: CircleX },
  cannot_tell: { label: "Cannot tell", tone: "info", icon: CircleHelp },
  no_answer: { label: "Cannot be checked", tone: "info", icon: CircleHelp },
} as const;

const blankTitles: Record<Blank, string> = {
  sources: "Who or what starts it?",
  targets: "What must be safe?",
  data: "Which data?",
  exits: "Which way out?",
  parts: "What must keep working?",
  loss: "What is lost?",
};

const holdsWords: Record<PromiseKind, string> = {
  never_reaches: "We followed every link and found no way there.",
  only_with_approval: "We followed every link and found no way there without a person's approval.",
  never_carries_out: "We followed every link. Nothing that starts it reaches both.",
  keeps_working: "No part that this needs stops, in any way that we know.",
};

const sameLoss = (a: Loss | null, b: Loss) => JSON.stringify(a) === JSON.stringify(b);

function Editor({
  graph,
  promises,
  draft,
  onDraft,
  onSave,
  onCancel,
}: {
  graph: GraphData;
  promises: PromiseItem[];
  draft: Draft;
  onDraft: (draft: Draft) => void;
  onSave: (promise: PromiseItem) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const name = namer(graph);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const pickerTitle = useRef<HTMLHeadingElement>(null);
  const sentence = useRef<HTMLParagraphElement>(null);
  const { blank } = draft;
  const shownBlank = useRef<Blank | null>(null);
  useEffect(() => {
    if (shownBlank.current !== blank) {
      setQuery("");
      if (blank) pickerTitle.current?.focus();
      // The picker closes after a choice, so the focus goes back to what was filled in.
      else
        sentence.current
          ?.querySelector<HTMLElement>(`[data-blank="${shownBlank.current}"]`)
          ?.focus();
    }
    shownBlank.current = blank;
  }, [blank]);

  const words = query.trim().toLocaleLowerCase();
  const all = [...graph.nodes].sort((a, b) => name(a.id).localeCompare(name(b.id)));
  const parts = all.filter((node) => name(node.id).toLocaleLowerCase().includes(words));
  const chosen = blank && blank !== "loss" ? idsOf(draft.lists[blank]) : [];
  const chosenMark = blank && blank !== "loss" ? markOf(draft.lists[blank]) : undefined;
  const taken = blank && blank !== "loss" ? takenParts(draft, blank) : new Set<string>();
  const next = emptyBlank(draft);

  function change(value: Draft) {
    setError("");
    onDraft(value);
  }

  function save() {
    if (next) {
      setError(`Choose a part first: ${blankTitles[next].toLocaleLowerCase()}`);
      onDraft({ ...draft, blank: next });
      return;
    }
    if (!draft.id && promises.length >= maxPromises) {
      setError(`You have ${maxPromises} promises already. Remove one first.`);
      return;
    }
    const promise = promiseFrom(draft, draft.id ?? newPromiseId(promises));
    if (!promise) return;
    if (promises.some((other) => other.id !== promise.id && samePromise(other, promise))) {
      setError("You have this promise already.");
      return;
    }
    onSave(promise);
  }

  return (
    <section
      className="promise-editor"
      aria-label={draft.id ? "Change the promise" : "New promise"}
    >
      <p className="promise-draft" ref={sentence}>
        {sentences[draft.kind].map((piece) => {
          if (typeof piece === "string")
            return <Fragment key={piece}>{wordsBetween(piece, draft)}</Fragment>;
          const [key, empty] = piece;
          const filled = blankWords(draft, key, name);
          return (
            <button
              key={key}
              data-blank={key}
              type="button"
              className={`promise-blank${filled ? "" : " empty"}`}
              aria-pressed={blank === key}
              aria-label={`${blankTitles[key]} ${filled || "Nothing chosen yet"}`}
              onClick={() => change({ ...draft, blank: key })}
            >
              <bdi>{filled || empty}</bdi>
            </button>
          );
        })}
        .
      </p>
      {blank && (
        <div className="promise-picker">
          <h4 ref={pickerTitle} tabIndex={-1} id={`${id}-picker`}>
            {blankTitles[blank]}
          </h4>
          {blank === "loss" ? (
            <ul className="pick-list" aria-label="Places">
              {lossChoices(graph).map((loss) => (
                <li key={lossWords(loss, name)}>
                  <button
                    type="button"
                    aria-pressed={sameLoss(draft.loss, loss)}
                    onClick={() => change({ ...draft, loss, blank: null })}
                  >
                    {lossWords(loss, name).replace(/^./, (letter) => letter.toLocaleUpperCase())}
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p>Click parts in the picture, or choose them here. You can choose more than one.</p>
          )}
          {blank && blank !== "loss" && canMark(draft.kind, blank) && (
            <>
              <h4 id={`${id}-marks`}>Or all parts with a mark</h4>
              <ul className="pick-list" aria-labelledby={`${id}-marks`}>
                {markNames.map((mark) => {
                  const Icon = markIcons[mark];
                  const marked = graph.nodes.filter((node) =>
                    node.marks?.some((other) => other.name === mark),
                  ).length;
                  return (
                    <li key={mark}>
                      <button
                        type="button"
                        aria-pressed={chosenMark === mark}
                        onClick={() => change(chooseMark(draft, blank, mark))}
                      >
                        <Icon size={16} aria-hidden="true" />
                        <span>
                          {markPhrases[mark].replace(/^./, (letter) => letter.toLocaleUpperCase())}{" "}
                          <small>
                            ({marked} {plural(marked, "part", "parts")} marked now)
                          </small>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
              <h4>Or parts</h4>
            </>
          )}
          {blank === "loss" && <h4>Or a part</h4>}
          {all.length > 12 && (
            <>
              <label htmlFor={`${id}-search`}>Find a part</label>
              <input
                id={`${id}-search`}
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </>
          )}
          {!parts.length && <p>No part has “{query}” in its name.</p>}
          <ul className="pick-list" aria-label="Parts">
            {parts.map((node) => {
              const loss: Loss = { type: "node", value: node.id };
              const on = blank === "loss" ? sameLoss(draft.loss, loss) : chosen.includes(node.id);
              const used = taken.has(node.id);
              return (
                <li key={node.id}>
                  <button
                    type="button"
                    aria-pressed={on}
                    disabled={used}
                    title={used ? "It stands in the other blank already" : undefined}
                    onClick={() =>
                      change(
                        blank === "loss"
                          ? { ...draft, loss, blank: null }
                          : togglePart(draft, blank as PartBlank, node.id),
                      )
                    }
                  >
                    {on && <Check size={16} aria-hidden="true" />}
                    <bdi>{name(node.id)}</bdi>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      <div className="button-row">
        {next && blank && blank !== next ? (
          <button
            className="primary-action"
            type="button"
            onClick={() => change({ ...draft, blank: next })}
          >
            Next: {blankTitles[next].toLocaleLowerCase()}
          </button>
        ) : (
          <button className="primary-action" type="button" onClick={save}>
            {draft.id ? "Save the change" : "Check this promise"}
          </button>
        )}
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </section>
  );
}

function Reason({
  graph,
  promise,
  verdict,
  canCorrect,
  onPart,
}: {
  graph: GraphData;
  promise: PromiseItem;
  verdict: Verdict;
  canCorrect: boolean;
  onPart: (id: string) => void;
}) {
  const name = namer(graph);
  if (verdict.answer === "no_answer") {
    return <p>{verdict.reason}</p>;
  }
  if (verdict.answer === "broken") {
    const titles =
      promise.kind === "never_carries_out" ? ["How it reads the data", "How it gets out"] : [""];
    return (
      <>
        {verdict.ways.map((way, index) => (
          <Fragment key={titles[index] ?? way.path.join()}>
            {titles[index] && <h5>{titles[index]}</h5>}
            <ol className="promise-steps">
              {waySteps(graph, promise, verdict, way).map((step) => (
                <li key={step.id}>{step.text}</li>
              ))}
            </ol>
            {way.path_shortened && <p>This way is long, so its middle is left out.</p>}
          </Fragment>
        ))}
      </>
    );
  }
  if (verdict.answer === "cannot_tell") {
    return (
      <ul className="promise-gaps">
        {gapsOf(graph, promise, verdict).map((gap) => (
          <li key={gap.key}>
            <span>{gap.text}</span>{" "}
            <span className="answer-reason">
              {canCorrect
                ? gap.help
                : "Show the original version to correct it. This version cannot be corrected."}
            </span>
            {graph.nodes.some((node) => node.id === gap.part) && (
              <button type="button" onClick={() => onPart(gap.part)}>
                Open <bdi>{name(gap.part)}</bdi>
              </button>
            )}
          </li>
        ))}
      </ul>
    );
  }
  return (
    <>
      <p>{holdsWords[promise.kind]}</p>
      {verdict.weakened.length > 0 && (
        <p>Still working, but weaker: {verdict.weakened.map(name).join(", ")}.</p>
      )}
      <p>This relies on the design as it is shown here:</p>
      <ul>
        {verdict.relies_on.map((fact) => (
          <li key={fact}>{fact}</li>
        ))}
      </ul>
    </>
  );
}

export function PromisesStep({
  graph,
  catalog,
  promises,
  onPromises,
  answers,
  draft,
  onDraft,
  opened,
  onOpen,
  canCorrect,
  onPart,
  onBack,
}: {
  graph: GraphData;
  catalog?: Catalog;
  promises: PromiseItem[];
  onPromises: (promises: PromiseItem[]) => void;
  answers: PromiseAnswers;
  draft: Draft | null;
  onDraft: (draft: Draft | null) => void;
  /** The promise whose reason is shown, in the list and on the picture. */
  opened: string | null;
  onOpen: (id: string | null) => void;
  /** Only the original version can be corrected. */
  canCorrect: boolean;
  onPart: (id: string) => void;
  onBack: () => void;
}) {
  const name = namer(graph);
  const title = useRef<HTMLHeadingElement>(null);
  const [choosing, setChoosing] = useState(false);
  const [removed, setRemoved] = useState<{ promise: PromiseItem; index: number } | null>(null);
  const suggestions = suggestPromises(graph, catalog, promises);
  const full = promises.length >= maxPromises;
  useEffect(() => {
    title.current?.focus();
  }, []);

  function start(kind: PromiseKind) {
    setChoosing(false);
    onDraft({ id: null, kind, lists: {}, loss: null, blank: blanksOf(kind)[0] ?? null });
  }

  function save(promise: PromiseItem) {
    const exists = promises.some((other) => other.id === promise.id);
    onPromises(
      exists
        ? promises.map((other) => (other.id === promise.id ? promise : other))
        : [...promises, promise],
    );
    setRemoved(null);
    onDraft(null);
    onOpen(promise.id);
    title.current?.focus();
  }

  function remove(promise: PromiseItem) {
    setRemoved({ promise, index: promises.indexOf(promise) });
    onPromises(promises.filter((other) => other !== promise));
    if (opened === promise.id) onOpen(null);
    title.current?.focus();
  }

  function edit(promise: PromiseItem) {
    const gone = new Set(goneParts(promise, graph));
    const next = draftOf(promise);
    for (const [blank, list] of Object.entries(next.lists))
      if (Array.isArray(list)) next.lists[blank as PartBlank] = list.filter((id) => !gone.has(id));
    if (next.loss?.type === "node" && gone.has(next.loss.value ?? "")) next.loss = null;
    onDraft({ ...next, blank: emptyBlank(next) ?? blanksOf(next.kind)[0] ?? null });
  }

  const counts = { broken: 0, cannot_tell: 0, holds: 0 };
  let waiting = 0;
  for (const promise of promises) {
    const answer = answers.answerOf(promise);
    if (!answer || answer.old) waiting += 1;
    else if (answer.verdict.answer !== "no_answer") counts[answer.verdict.answer] += 1;
  }
  const spoken =
    !promises.length || answers.error
      ? ""
      : waiting
        ? "Checking your promises…"
        : [
            counts.broken && `${counts.broken} broken`,
            counts.cannot_tell && `${counts.cannot_tell} cannot tell`,
            counts.holds && `${counts.holds} ${counts.holds === 1 ? "holds" : "hold"}`,
          ]
            .filter(Boolean)
            .join(", ");

  return (
    <section className="studio-step stress-step promises-step" aria-labelledby="promises-title">
      <button type="button" className="back-action" onClick={onBack}>
        <ChevronLeft size={18} aria-hidden="true" /> Other questions
      </button>
      <h3 id="promises-title" ref={title} tabIndex={-1}>
        What must always be true?
      </h3>
      <p>
        Write a promise, and see whether this design keeps it.{" "}
        <span className="promise-preview">Preview</span> This checks the design as it is shown here,
        not the system that runs.
      </p>
      <p role="status" className={spoken ? "promise-count" : "visually-hidden"}>
        {spoken}
        {answers.changed && !waiting && <strong> {answers.changed}</strong>}
      </p>
      {answers.error && (
        <div className="request-message" role="alert">
          <p>{answers.error} The answers below may be old.</p>
          <button type="button" onClick={answers.retry}>
            Check again
          </button>
        </div>
      )}
      {promises.length > 0 && (
        <ul className="answer-list" aria-label="Your promises">
          {promises.map((promise) => {
            const answer = answers.answerOf(promise);
            const gone = goneParts(promise, graph);
            const look = answer ? verdictWords[answer.verdict.answer] : null;
            const Icon = look?.icon ?? CircleHelp;
            const on = opened === promise.id;
            return (
              <li key={promise.id} className="promise">
                <button
                  type="button"
                  className={`answer-item${on ? " on" : ""}`}
                  aria-expanded={on}
                  onClick={() => onOpen(on ? null : promise.id)}
                >
                  <span className={`answer-dot dot-${look?.tone ?? "info"}`}>
                    <Icon size={16} aria-hidden="true" />
                  </span>
                  <span>
                    <b className={`promise-verdict verdict-${look?.tone ?? "info"}`}>
                      {look?.label ?? (answers.error ? "Not checked" : "Checking…")}
                      {answer?.old && " (old answer)"}
                    </b>
                    <span className="promise-sentence" dir="auto">
                      {promiseSentence(promise, name)}
                    </span>
                  </span>
                </button>
                {on && (
                  <div className="promise-reason">
                    {answer && !answer.old && !gone.length && (
                      <Reason
                        graph={graph}
                        promise={promise}
                        verdict={answer.verdict}
                        canCorrect={canCorrect}
                        onPart={onPart}
                      />
                    )}
                    {gone.length > 0 && (
                      <p>
                        {gone.length === 1 ? "A part" : `${gone.length} parts`} of this promise{" "}
                        {gone.length === 1 ? "is" : "are"} not in this design. Choose another part,
                        or remove the promise.
                      </p>
                    )}
                    <div className="button-row">
                      <button type="button" onClick={() => edit(promise)}>
                        {gone.length ? "Choose another part" : "Change it"}
                      </button>
                      <button type="button" onClick={() => remove(promise)}>
                        Remove
                      </button>
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {removed && (
        <p className="promise-removed" role="status">
          The promise was removed.{" "}
          <button
            type="button"
            onClick={() => {
              onPromises(promises.toSpliced(removed.index, 0, removed.promise));
              setRemoved(null);
              title.current?.focus();
            }}
          >
            Bring it back
          </button>
        </p>
      )}
      {draft ? (
        <Editor
          key={`${draft.id} ${draft.kind}`}
          graph={graph}
          promises={promises}
          draft={draft}
          onDraft={onDraft}
          onSave={save}
          onCancel={() => {
            onDraft(null);
            title.current?.focus();
          }}
        />
      ) : full ? (
        <p>You have {maxPromises} promises, the most that one design can have.</p>
      ) : (
        <>
          {suggestions.length > 0 && (
            <section aria-labelledby="promise-suggestions">
              <h4 id="promise-suggestions">Ideas for this design</h4>
              <ul className="answer-list">
                {suggestions.map((promise) => (
                  <li key={promise.id}>
                    <button
                      type="button"
                      className="answer-item"
                      onClick={() => save({ ...promise, id: newPromiseId(promises) })}
                    >
                      <span className="answer-dot dot-info">
                        <Plus size={16} aria-hidden="true" />
                      </span>
                      <span>
                        <span className="visually-hidden">Add: </span>
                        <span dir="auto">{promiseSentence(promise, name)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {promises.length > 0 && !choosing ? (
            <div className="button-row">
              <button type="button" onClick={() => setChoosing(true)}>
                <Plus size={18} aria-hidden="true" /> Write another promise
              </button>
            </div>
          ) : (
            <section aria-labelledby="promise-kinds">
              <h4 id="promise-kinds">Write your own</h4>
              {kinds.map((kind) => (
                <button
                  key={kind}
                  type="button"
                  className="choice-card"
                  onClick={() => start(kind)}
                >
                  <span className="choice-copy">
                    {sentences[kind].map((piece) => (typeof piece === "string" ? piece : "…"))}
                  </span>
                  <ChevronRight className="choice-end" size={20} aria-hidden="true" />
                </button>
              ))}
            </section>
          )}
        </>
      )}
    </section>
  );
}
