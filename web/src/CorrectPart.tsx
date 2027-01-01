import { type FormEvent, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  type Catalog,
  type CatalogProduct,
  type Correction,
  catalogProducts,
  type GraphNode,
  type MarkName,
  markIcons,
  markNames,
  markWords,
  PartIcon,
  productOf,
  readable,
  somethingElse,
  writtenEngine,
} from "./graph";

/** A form to correct the name, the type and the marks of a part that was read wrongly. */
export function CorrectPart({
  node,
  catalog,
  onSave,
  onCancel,
}: {
  node: GraphNode;
  catalog: Catalog;
  onSave: (correction: Correction) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const products = useMemo(() => catalogProducts(catalog), [catalog]);
  // A type that the catalog lists under another name of the same product stays as it was read.
  const current = productOf(catalog, node);
  const recorded = writtenEngine(node);
  const read = products.find(
    ({ kind, engine, match }) =>
      (kind === node.kind && !engine) ||
      (!!current?.serviceName &&
        (!current.engines || !!recorded) &&
        match.serviceName === current.serviceName &&
        match.productIcon === current.productIcon),
  );
  // "Something else" keeps a type the catalog does not know, so a name can be fixed alone.
  const otherKind = current ? somethingElse : node.kind;
  const unread =
    current?.engines && !recorded
      ? `${current.generalName ?? current.serviceName} (engine not known)`
      : current?.serviceName;
  const [name, setName] = useState(node.name);
  // Undefined until the person picks a type, because the list of products may still be loading.
  const [picked, setPicked] = useState<CatalogProduct | null>();
  const chosen = picked === undefined ? read : picked;
  const [marks, setMarks] = useState<MarkName[]>(() => node.marks?.map((mark) => mark.name) ?? []);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const nameRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    nameRef.current?.focus();
  }, []);

  const words = query.trim().toLocaleLowerCase();
  const shown = words
    ? products.filter(
        (product) =>
          (product.match.serviceName ?? "").toLocaleLowerCase().includes(words) ||
          product.kind.toLocaleLowerCase().includes(words) ||
          readable(product.match.capabilityName ?? "")
            .toLocaleLowerCase()
            .includes(words),
      )
    : products;

  function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("Enter a name for this part.");
      nameRef.current?.focus();
      return;
    }
    // A product from another cloud moves the part to that cloud. "Something else" keeps its cloud.
    onSave({
      name: trimmed,
      kind: chosen === read || picked === undefined ? node.kind : (chosen?.kind ?? otherKind),
      provider: chosen?.match.provider ?? node.provider,
      ...(chosen?.engine ? { engine: chosen === read ? recorded : chosen.engine } : {}),
      // In the order of the list, so that the same marks give the same correction.
      ...(marks.length || node.marks?.length
        ? { marks: markNames.filter((mark) => marks.includes(mark)) }
        : {}),
    });
  }

  return (
    <form className="correct-part" onSubmit={submit} noValidate>
      <h4>Correct this part</h4>
      <label htmlFor={`${id}-name`}>Name</label>
      <input
        ref={nameRef}
        id={`${id}-name`}
        value={name}
        maxLength={200}
        required
        aria-invalid={!!error}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(event) => {
          setName(event.target.value);
          setError("");
        }}
      />
      {error && (
        <p id={`${id}-error`} className="field-error">
          {error}
        </p>
      )}
      <fieldset>
        <legend>Type</legend>
        <label htmlFor={`${id}-search`}>Search products</label>
        <input
          id={`${id}-search`}
          type="search"
          value={query}
          placeholder="For example, queue"
          onChange={(event) => setQuery(event.target.value)}
        />
        <p className="correct-chosen" aria-live="polite">
          Chosen:{" "}
          {chosen?.match.serviceName ??
            (picked === undefined ? unread : undefined) ??
            "Something else"}
        </p>
        {!products.length && (
          <p>The list of products is unavailable. You can still correct the name.</p>
        )}
        {!!products.length && !shown.length && <p>No products match “{query}”.</p>}
        <ul className="correct-options">
          {shown.map((product) => (
            <li key={`${product.kind} ${product.engine ?? ""}`}>
              <label>
                <input
                  type="radio"
                  name={`${id}-kind`}
                  checked={chosen === product}
                  onChange={() => setPicked(product)}
                />
                <PartIcon match={product.match} />
                <span>{product.match.serviceName}</span>
              </label>
            </li>
          ))}
          <li>
            <label>
              <input
                type="radio"
                name={`${id}-kind`}
                checked={picked === null || (picked === undefined && !current)}
                onChange={() => setPicked(null)}
              />
              <PartIcon />
              <span>Something else</span>
            </label>
          </li>
        </ul>
      </fieldset>
      <fieldset>
        <legend>Marks</legend>
        <p className="correct-hint">
          Promises can name all parts with a mark. No mark does not mean that a part is safe.
        </p>
        <ul className="correct-marks">
          {markNames.map((mark) => {
            const Icon = markIcons[mark];
            const guessed = node.marks?.find(
              (other) => other.name === mark && other.evidence.status === "inferred",
            );
            return (
              <li key={mark}>
                <label>
                  <input
                    type="checkbox"
                    checked={marks.includes(mark)}
                    onChange={(event) =>
                      setMarks((current) =>
                        event.target.checked
                          ? [...current, mark]
                          : current.filter((other) => other !== mark),
                      )
                    }
                  />
                  <Icon size={16} aria-hidden="true" focusable="false" />
                  <span>
                    {markWords[mark]}
                    {guessed && (
                      <>
                        {" "}
                        <small>(guessed from the type)</small>
                      </>
                    )}
                  </span>
                </label>
              </li>
            );
          })}
        </ul>
      </fieldset>
      <div className="button-row">
        <button className="primary" type="submit">
          Save correction
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
