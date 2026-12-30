import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import {
  type ConnectionKind,
  type EvidenceStatus,
  evidenceWords,
  type FailureAnswer,
  type GraphConnection,
  type GraphData,
  type GraphNode,
  isFailureAnswer,
  type LinkCorrection,
  type LinkCorrections,
  linkCause,
  linkEffect,
  linkKind,
  linkLimitProblem,
  linkMeanings,
  linkProblem,
  linkSentence,
  newLinkId,
} from "./graph";

type Name = (id: string) => string;

// Worded apart from the evidence of the part, so the two are not mixed up.
const linkEvidence: Record<EvidenceStatus, string> = {
  observed: "This link is in your input.",
  proposed: "Archmorph proposed this link.",
  inferred: "This link was inferred, not read. Check it.",
  stated: "You stated this link.",
};
/** `id: null` adds a link. `link: null` undoes the correction of the link. */
export type LinkChange = (id: string | null, link: LinkCorrection | null, message: string) => void;

const sentence = (link: { source: string; target: string; kind?: ConnectionKind }, name: Name) => {
  const words = linkSentence(link, name);
  return words.endsWith(".") ? words : `${words}.`;
};

/** The graph with one link changed or added, to tell what the change would do. */
function withLink(graph: GraphData, id: string | null, link: LinkCorrection): GraphData {
  const others = graph.connections.filter((connection) => connection.id !== id);
  return {
    ...graph,
    connections: [
      ...others,
      {
        id: id ?? newLinkId(graph, {}),
        ...link,
        evidence: { source: "Proposed", status: "stated" },
        kind_status: "stated",
      },
    ],
  };
}

type Effect = { text: string; known: boolean; pending: boolean };

/** What the link would change, from the failure test on the graph that holds it. */
function useLinkEffect(
  graph: GraphData,
  id: string | null,
  link: LinkCorrection | null,
  name: Name,
): Effect {
  const body = link
    ? JSON.stringify({
        graph: withLink(graph, id, link),
        failure: { type: "node", value: linkCause(link) },
      })
    : "";
  const [answer, setAnswer] = useState<{ body: string; result: FailureAnswer | null } | null>(null);
  useEffect(() => {
    if (!body) return;
    const controller = new AbortController();
    fetch("/api/stress/failure", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      signal: controller.signal,
    })
      .then(async (response) => {
        const data: unknown = response.ok ? await response.json() : null;
        setAnswer({ body, result: isFailureAnswer(data) ? data : null });
      })
      .catch(() => {
        if (!controller.signal.aborted) setAnswer({ body, result: null });
      });
    return () => controller.abort();
  }, [body]);
  if (!link) return { text: "", known: false, pending: false };
  if (answer?.body !== body)
    return { text: "Working out what this changes…", known: false, pending: true };
  if (!answer.result)
    return {
      text: "We could not work out what this changes. You can still save it.",
      known: false,
      pending: false,
    };
  return { text: linkEffect(answer.result, link, name), known: true, pending: false };
}

/** Moves focus into a form when it opens, so keyboard users keep their place. */
function useFocusFirst<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  useEffect(() => {
    ref.current?.querySelector<HTMLElement>("input, button")?.focus();
  }, []);
  return ref;
}

/** The links of a part as sentences, and the ways to correct them. */
export function CorrectLinks({
  node,
  graph,
  reading,
  corrections,
  name,
  onChange,
  drawn,
  onDrawnDone,
}: {
  node: GraphNode;
  graph: GraphData;
  /** The links as they were read. */
  reading: GraphConnection[];
  corrections: LinkCorrections;
  name: Name;
  /** When set, the links can be corrected. */
  onChange?: LinkChange;
  /** The other part of a link drawn on the canvas from this part. */
  drawn?: string | null;
  onDrawnDone?: () => void;
}) {
  const id = useId();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [asking, setAsking] = useState<string | null>(null);
  const [turning, setTurning] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [problem, setProblem] = useState<{ id: string; text: string } | null>(null);
  const links = graph.connections.filter(
    (connection) => connection.source === node.id || connection.target === node.id,
  );
  const removed = Object.entries(corrections).filter(
    ([, link]) => link.removed && (link.source === node.id || link.target === node.id),
  );
  const readById = new Map(reading.map((connection) => [connection.id, connection]));
  const focusHeading = () => headingRef.current?.focus();

  function change(linkId: string | null, link: LinkCorrection | null, message: string) {
    setProblem(null);
    onChange?.(linkId, link, message);
  }

  const turned = (connection: GraphConnection) => ({
    source: connection.target,
    target: connection.source,
    kind: linkKind(connection),
  });

  function turnAround(connection: GraphConnection) {
    const refused = linkProblem(graph, { id: connection.id, ...turned(connection) }, name);
    setAsking(null);
    if (refused) {
      setTurning(null);
      setProblem({ id: connection.id, text: refused });
      return;
    }
    setProblem(null);
    setTurning(turning === connection.id ? null : connection.id);
  }

  function restore(linkId: string, link: LinkCorrection) {
    const back = { source: link.source, target: link.target, kind: link.kind };
    const fromReading = back.source === back.target && readById.has(linkId);
    const refused = fromReading
      ? linkLimitProblem(graph, linkId)
      : linkProblem(graph, { id: linkId, ...back }, name);
    if (refused) {
      setProblem({ id: linkId, text: refused });
      return;
    }
    change(linkId, back, `Restored: ${sentence(back, name)}`);
    focusHeading();
  }

  return (
    <div className="part-links">
      <h4 id={`${id}-links`} ref={headingRef} tabIndex={-1}>
        Links
      </h4>
      {links.length ? (
        <ul className="link-list" aria-labelledby={`${id}-links`}>
          {links.map((connection) => {
            const kind = linkKind(connection);
            const correction = Object.hasOwn(corrections, connection.id)
              ? corrections[connection.id]
              : undefined;
            const before = readById.get(connection.id);
            const textId = `${id}-${connection.id}`;
            const ask = (
              <button
                key="ask"
                type="button"
                aria-describedby={textId}
                aria-expanded={asking === connection.id}
                onClick={() => {
                  setTurning(null);
                  // A link from a part to itself, or one of two between the same parts, can only
                  // be removed.
                  const refused = linkProblem(graph, { ...connection, kind }, name);
                  if (refused) {
                    setAsking(null);
                    setProblem({ id: connection.id, text: refused });
                    return;
                  }
                  setAsking(asking === connection.id ? null : connection.id);
                }}
              >
                What does it mean?
              </button>
            );
            return (
              <li key={connection.id}>
                <p id={textId} className="link-sentence">
                  {sentence(connection, name)}
                </p>
                <p className="link-evidence">
                  {correction && !before ? (
                    "Added by you."
                  ) : correction && before ? (
                    <>
                      {evidenceWords.stated} Read before as: {sentence(before, name)}
                    </>
                  ) : connection.kind_status === "inferred" && kind !== "unknown" ? (
                    "Meaning inferred, not read. Check it."
                  ) : (
                    linkEvidence[connection.evidence.status]
                  )}
                </p>
                {onChange && (
                  <div className="link-actions">
                    {kind === "unknown" && ask}
                    <button
                      type="button"
                      aria-describedby={textId}
                      aria-expanded={turning === connection.id}
                      onClick={() => turnAround(connection)}
                    >
                      Turn around
                    </button>
                    <button
                      type="button"
                      aria-describedby={textId}
                      onClick={() => {
                        change(
                          connection.id,
                          {
                            source: connection.source,
                            target: connection.target,
                            kind,
                            removed: true,
                          },
                          `Removed: ${sentence(connection, name)} You can restore it under Removed links.`,
                        );
                        focusHeading();
                      }}
                    >
                      Remove
                    </button>
                    {kind !== "unknown" && ask}
                    {correction && (
                      <button
                        type="button"
                        aria-describedby={textId}
                        onClick={() => {
                          const refused =
                            before &&
                            before.source !== before.target &&
                            linkProblem(graph, { ...before, id: connection.id }, name);
                          if (refused) {
                            setProblem({ id: connection.id, text: refused });
                            return;
                          }
                          change(
                            connection.id,
                            null,
                            before
                              ? `Correction undone. ${sentence(before, name)}`
                              : `Added link undone. ${sentence(connection, name)}`,
                          );
                          focusHeading();
                        }}
                      >
                        {before ? "Undo correction" : "Undo adding"}
                      </button>
                    )}
                  </div>
                )}
                {problem?.id === connection.id && (
                  <p className="field-error" role="alert">
                    {problem.text}
                  </p>
                )}
                {onChange && turning === connection.id && (
                  <TurnAround
                    graph={graph}
                    id={connection.id}
                    link={turned(connection)}
                    name={name}
                    onSave={(link, effect) => {
                      setTurning(null);
                      change(
                        connection.id,
                        link,
                        `Turned around: ${sentence(link, name)}${effect ? ` ${effect}` : ""}`,
                      );
                      focusHeading();
                    }}
                    onCancel={() => {
                      setTurning(null);
                      focusHeading();
                    }}
                  />
                )}
                {onChange && asking === connection.id && (
                  <Meaning
                    graph={graph}
                    connection={connection}
                    name={name}
                    onSave={(next, effect) => {
                      setAsking(null);
                      const link = {
                        source: connection.source,
                        target: connection.target,
                        kind: next,
                      };
                      change(
                        connection.id,
                        link,
                        `Changed: ${sentence(link, name)}${effect ? ` ${effect}` : ""}`,
                      );
                      focusHeading();
                    }}
                    onCancel={() => {
                      setAsking(null);
                      focusHeading();
                    }}
                  />
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <p>No links.</p>
      )}
      {!!removed.length && (
        <>
          <h5 id={`${id}-removed`}>Removed links</h5>
          <ul className="link-list" aria-labelledby={`${id}-removed`}>
            {removed.map(([linkId, link]) => (
              <li key={linkId}>
                <p id={`${id}-${linkId}`} className="link-sentence">
                  {sentence(link, name)}
                </p>
                {onChange && (
                  <div className="link-actions">
                    <button
                      type="button"
                      aria-describedby={`${id}-${linkId}`}
                      onClick={() => restore(linkId, link)}
                    >
                      Restore
                    </button>
                  </div>
                )}
                {problem?.id === linkId && (
                  <p className="field-error" role="alert">
                    {problem.text}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {onChange &&
        (adding || drawn ? (
          <AddLink
            key={drawn ?? ""}
            node={node}
            graph={graph}
            name={name}
            other={drawn ?? undefined}
            onSave={(link, effect) => {
              setAdding(false);
              onDrawnDone?.();
              change(null, link, `Added: ${sentence(link, name)}${effect ? ` ${effect}` : ""}`);
              focusHeading();
            }}
            onCancel={() => {
              setAdding(false);
              onDrawnDone?.();
              focusHeading();
            }}
          />
        ) : (
          <button type="button" className="correct-action" onClick={() => setAdding(true)}>
            Add a link
          </button>
        ))}
    </div>
  );
}

function Meaning({
  graph,
  connection,
  name,
  onSave,
  onCancel,
}: {
  graph: GraphData;
  connection: GraphConnection;
  name: Name;
  onSave: (kind: ConnectionKind, effect: string) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const formRef = useFocusFirst<HTMLFormElement>();
  const current = linkKind(connection);
  const [kind, setKind] = useState<ConnectionKind | null>(current === "unknown" ? null : current);
  const link = kind ? { source: connection.source, target: connection.target, kind } : null;
  // The graph can change while the form is open, so the link is checked again.
  const refused = linkProblem(graph, connection, name);
  const effect = useLinkEffect(graph, connection.id, refused ? null : link, name);
  return (
    <form
      ref={formRef}
      className="correct-part link-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (kind && !refused && !effect.pending) onSave(kind, effect.known ? effect.text : "");
      }}
    >
      <fieldset>
        <legend>What does it mean?</legend>
        {linkMeanings(connection, name).map((meaning) => (
          <label key={meaning.kind} className="link-choice">
            <input
              type="radio"
              name={`${id}-kind`}
              checked={kind === meaning.kind}
              onChange={() => setKind(meaning.kind)}
            />
            <span>{meaning.words}</span>
          </label>
        ))}
      </fieldset>
      <p className="link-effect" aria-live="polite">
        {refused ? "" : link ? effect.text : "Choose a meaning to see what it changes."}
      </p>
      {refused && (
        <p className="field-error" role="alert">
          {refused}
        </p>
      )}
      <div className="button-row">
        <button
          className="primary"
          type="submit"
          disabled={!kind || kind === current || !!refused || effect.pending}
        >
          Save meaning
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function AddLink({
  node,
  graph,
  name,
  other: drawnOther,
  onSave,
  onCancel,
}: {
  node: GraphNode;
  graph: GraphData;
  name: Name;
  other?: string;
  onSave: (link: LinkCorrection, effect: string) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const formRef = useFocusFirst<HTMLFormElement>();
  const [kind, setKind] = useState<ConnectionKind | null>(null);
  const [outgoing, setOutgoing] = useState(true);
  const [other, setOther] = useState<string | null>(drawnOther ?? null);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const words = query.trim().toLocaleLowerCase();
  const parts = graph.nodes.filter(
    (part) =>
      part.id !== node.id &&
      (!words ||
        part.id === other ||
        name(part.id).toLocaleLowerCase().includes(words) ||
        part.kind.toLocaleLowerCase().includes(words)),
  );
  const ends = other && {
    source: outgoing ? node.id : other,
    target: outgoing ? other : node.id,
  };
  const link = ends && kind ? { ...ends, kind } : null;
  const refused = link ? linkProblem(graph, link, name) : "";
  const effect = useLinkEffect(graph, null, refused ? null : link, name);
  const otherName = other ? name(other) : "the other part";

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!kind) setError("Choose what the link means.");
    else if (!link) setError("Choose the other part.");
    else if (!refused && !effect.pending) onSave(link, effect.known ? effect.text : "");
  }

  return (
    <form ref={formRef} className="correct-part link-form" onSubmit={submit} noValidate>
      <h5>Add a link</h5>
      <fieldset>
        <legend>What does it mean?</legend>
        {linkMeanings(
          {
            source: outgoing ? name(node.id) : otherName,
            target: outgoing ? otherName : name(node.id),
          },
          (words) => words,
        ).map((meaning) => (
          <label key={meaning.kind} className="link-choice">
            <input
              type="radio"
              name={`${id}-kind`}
              checked={kind === meaning.kind}
              onChange={() => {
                setKind(meaning.kind);
                setError("");
              }}
            />
            <span>{meaning.words}</span>
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend>Direction</legend>
        <label className="link-choice">
          <input
            type="radio"
            name={`${id}-direction`}
            checked={outgoing}
            onChange={() => setOutgoing(true)}
          />
          <span>
            From {name(node.id)} to {otherName}
          </span>
        </label>
        <label className="link-choice">
          <input
            type="radio"
            name={`${id}-direction`}
            checked={!outgoing}
            onChange={() => setOutgoing(false)}
          />
          <span>
            From {otherName} to {name(node.id)}
          </span>
        </label>
      </fieldset>
      <fieldset>
        <legend>The other part</legend>
        <label htmlFor={`${id}-search`}>Search parts</label>
        <input
          id={`${id}-search`}
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        {!parts.length && <p>No parts match “{query}”.</p>}
        <ul className="correct-options">
          {parts.map((part) => (
            <li key={part.id}>
              <label>
                <input
                  type="radio"
                  name={`${id}-other`}
                  checked={other === part.id}
                  onChange={() => {
                    setOther(part.id);
                    setError("");
                  }}
                />
                <span>{name(part.id)}</span>
              </label>
            </li>
          ))}
        </ul>
      </fieldset>
      <p className="link-effect" aria-live="polite">
        {link && !refused ? `${sentence(link, name)} ${effect.text}` : ""}
      </p>
      {(error || refused) && (
        <p className="field-error" role="alert">
          {error || refused}
        </p>
      )}
      <div className="button-row">
        <button className="primary" type="submit" disabled={effect.pending}>
          Save link
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function TurnAround({
  graph,
  id,
  link,
  name,
  onSave,
  onCancel,
}: {
  graph: GraphData;
  id: string;
  link: LinkCorrection;
  name: Name;
  onSave: (link: LinkCorrection, effect: string) => void;
  onCancel: () => void;
}) {
  const formRef = useFocusFirst<HTMLFormElement>();
  // The graph can change while the form is open, so the direction is checked again.
  const refused = linkProblem(graph, { id, ...link }, name);
  const effect = useLinkEffect(graph, id, refused ? null : link, name);
  return (
    <form
      ref={formRef}
      className="correct-part link-form"
      aria-label="Turn around"
      onSubmit={(event) => {
        event.preventDefault();
        if (!refused && !effect.pending) onSave(link, effect.known ? effect.text : "");
      }}
    >
      <p className="link-effect" aria-live="polite">
        {refused ? "" : `${sentence(link, name)} ${effect.text}`}
      </p>
      {refused && (
        <p className="field-error" role="alert">
          {refused}
        </p>
      )}
      <div className="button-row">
        <button className="primary" type="submit" disabled={!!refused || effect.pending}>
          Save direction
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
