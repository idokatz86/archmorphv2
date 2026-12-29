import { type FormEvent, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  type Catalog,
  type Correction,
  catalogProducts,
  type GraphNode,
  PartIcon,
  productOf as productOfPart,
  readable,
  somethingElse,
} from "./graph";

/** A form to correct the name and the type of a part that was read wrongly. */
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
  const productOf = (kind: string) => {
    const match = catalog.get(kind);
    return products.find(
      (product) =>
        product.kind === kind ||
        (!!match?.serviceName &&
          product.match.serviceName === match.serviceName &&
          product.match.productIcon === match.productIcon),
    );
  };
  // "Something else" keeps a type the catalog does not know, so a name can be fixed alone.
  const otherKind = productOf(node.kind) ? somethingElse : node.kind;
  const [name, setName] = useState(node.name);
  const [kind, setKind] = useState(node.kind);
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
  const chosen = productOf(kind);

  function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("Enter a name for this part.");
      nameRef.current?.focus();
      return;
    }
    // A product from another cloud moves the part to that cloud. "Something else" keeps its cloud.
    onSave({ name: trimmed, kind, provider: chosen?.match.provider ?? node.provider });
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
          {(kind === node.kind ? productOfPart(catalog, node) : chosen?.match)?.serviceName ??
            "Something else"}
        </p>
        {!products.length && (
          <p>The list of products is unavailable. You can still correct the name.</p>
        )}
        {!!products.length && !shown.length && <p>No products match “{query}”.</p>}
        <ul className="correct-options">
          {shown.map((product) => (
            <li key={product.kind}>
              <label>
                <input
                  type="radio"
                  name={`${id}-kind`}
                  value={product.kind}
                  checked={chosen === product}
                  onChange={() => setKind(product.kind)}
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
                value={otherKind}
                checked={!chosen}
                onChange={() => setKind(otherKind)}
              />
              <PartIcon />
              <span>Something else</span>
            </label>
          </li>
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
