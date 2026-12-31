import { Undo2 } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { isRecord } from "./graph";
import { RequestMessage, type RequestState } from "./StudioSteps";

export type DesignQuestion = { question: string; options: string[]; chosen: string };
export type DesignNotes = {
  title: string;
  summary: string;
  assumptions: string[];
  questions: DesignQuestion[];
};
/** What the person asked for, and what the app decided about it. */
export type Proposal = { text: string; notes: DesignNotes };

/** The limit of the server for one change. */
const maxChange = 4000;

const isText = (value: unknown, limit: number): value is string =>
  typeof value === "string" && value.length <= limit;

/** A proposal in a saved design, which can come from someone else. */
export function isProposal(value: unknown): value is Proposal {
  if (!isRecord(value) || !isText(value.text, 20_000) || !isRecord(value.notes)) return false;
  const { title, summary, assumptions, questions } = value.notes;
  return (
    isText(title, 200) &&
    isText(summary, 2000) &&
    Array.isArray(assumptions) &&
    assumptions.length <= 20 &&
    assumptions.every((item) => isText(item, 1000)) &&
    Array.isArray(questions) &&
    questions.length <= 10 &&
    questions.every(
      (item) =>
        isRecord(item) &&
        isText(item.question, 1000) &&
        isText(item.chosen, 1000) &&
        Array.isArray(item.options) &&
        item.options.length <= 10 &&
        item.options.every((option) => isText(option, 1000)),
    )
  );
}

/** The words for the server: each answer that is new, and what the person wrote. */
export function changeRequest(
  questions: DesignQuestion[],
  answers: Record<string, string>,
  wish: string,
) {
  const chosen = questions
    .filter(({ question, chosen }) => (answers[question] ?? chosen) !== chosen)
    .map(({ question }) => `${question} ${answers[question]}`);
  return [...chosen, wish.trim()].filter(Boolean).join("\n");
}

/** Says how a proposed design works and what was assumed, and lets the person change it. */
export function AboutDesign({
  proposal,
  onChange,
  onCancel,
  onBack,
  backTo,
  changes,
  request,
  takesFocus = false,
}: {
  proposal: Proposal;
  onChange: (change: string) => void;
  onCancel: () => void;
  /** Set when there is an earlier design to go back to. */
  onBack?: () => void;
  /** The change that going back undoes. */
  backTo?: string;
  /** What the last change did to the design. */
  changes?: ReactNode;
  request: RequestState;
  /** True when it replaces an earlier design, whose controls had the focus. */
  takesFocus?: boolean;
}) {
  const id = useId();
  const titleRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (takesFocus) titleRef.current?.focus();
  }, [takesFocus]);
  const { title, summary, assumptions, questions } = proposal.notes;
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [wish, setWish] = useState("");
  const change = changeRequest(questions, answers, wish);
  const tooLong = change.length > maxChange;
  return (
    <section className="studio-step about-design" aria-labelledby="about-title">
      <h3 ref={titleRef} id="about-title" tabIndex={-1} dir="auto">
        {title}
      </h3>
      {changes}
      <p dir="auto">{summary}</p>
      <p className="about-status">
        This is a proposal. Check it with the people who will build it.
      </p>
      {assumptions.length > 0 && (
        <details>
          <summary>What we assumed ({assumptions.length})</summary>
          <ul>
            {assumptions.map((item) => (
              <li key={item} dir="auto">
                {item}
              </li>
            ))}
          </ul>
        </details>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (change && !tooLong && !request.loading) onChange(change);
        }}
      >
        {questions.map(({ question, options, chosen }, index) => (
          <fieldset key={question} disabled={request.loading}>
            <legend dir="auto">{question}</legend>
            {options.map((option) => (
              <label key={option} className="about-option">
                <input
                  type="radio"
                  name={`${id}-${index}`}
                  checked={(answers[question] ?? chosen) === option}
                  onChange={() => setAnswers({ ...answers, [question]: option })}
                />
                <span dir="auto">{option}</span>
              </label>
            ))}
          </fieldset>
        ))}
        <label htmlFor={`${id}-wish`}>What should be different?</label>
        <textarea
          id={`${id}-wish`}
          rows={3}
          dir="auto"
          value={wish}
          readOnly={request.loading}
          maxLength={3000}
          placeholder="For example, add a second region or use our SAP system"
          onChange={(event) => setWish(event.target.value)}
        />
        {tooLong && (
          <p className="field-error" role="alert">
            This is too long to send at once. Shorten your text, or change one thing at a time.
          </p>
        )}
        <div className="button-row">
          <button
            className="primary-action"
            type="submit"
            disabled={!change || tooLong || request.loading}
          >
            {request.loading ? "Changing the design…" : "Change the design"}
          </button>
          {request.loading && (
            <button type="button" onClick={onCancel}>
              Cancel
            </button>
          )}
          {onBack && !request.loading && (
            <button type="button" onClick={onBack} aria-describedby={`${id}-back`}>
              <Undo2 size={18} aria-hidden="true" /> Go back to the design before
            </button>
          )}
        </div>
        {onBack && backTo && !request.loading && (
          <p id={`${id}-back`} className="about-status" dir="auto">
            Undo: {backTo}
          </p>
        )}
      </form>
      {request.loading ? (
        <p role="status">This takes up to a minute.</p>
      ) : (
        <RequestMessage request={request} />
      )}
    </section>
  );
}
