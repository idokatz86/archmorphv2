import { useCallback, useEffect, useRef, useState } from "react";
import type { GraphData } from "./graph";
import { changedAnswers, checkPromises, type PromiseItem, type Verdict } from "./promises";

type Checked = {
  graph: GraphData | null;
  version: string;
  results: Map<string, { promise: PromiseItem; verdict: Verdict }>;
};
const nothing: Checked = { graph: null, version: "", results: new Map() };

/**
 * Keeps the answers of all promises up to date with the design that is shown. An answer about an
 * earlier design stays as old until the new one is there, and a late answer is never used.
 */
export function usePromises(graph: GraphData | null, version: string, promises: PromiseItem[]) {
  const [checked, setChecked] = useState<Checked>(nothing);
  const [error, setError] = useState("");
  const [changed, setChanged] = useState("");
  const [attempt, setAttempt] = useState(0);
  const latest = useRef(checked);
  latest.current = checked;

  // biome-ignore lint/correctness/useExhaustiveDependencies: a new attempt asks again
  useEffect(() => {
    setError("");
    if (!graph || !promises.length) return;
    const before = latest.current;
    const sameGraph = before.graph === graph;
    const todo = promises.filter(
      (promise) => !sameGraph || before.results.get(promise.id)?.promise !== promise,
    );
    if (!todo.length) return;
    const controller = new AbortController();
    checkPromises(graph, todo, controller.signal).then(
      (verdicts) => {
        if (controller.signal.aborted) return;
        const results: Checked["results"] = new Map();
        for (const promise of promises) {
          const verdict = verdicts.get(promise.id);
          const earlier = before.results.get(promise.id);
          if (verdict) results.set(promise.id, { promise, verdict });
          else if (earlier && sameGraph) results.set(promise.id, earlier);
        }
        if (!sameGraph && before.graph) {
          // Only the same sentence can change its answer. A rewritten one is a new question.
          const old = new Map(
            [...before.results]
              .filter(([id, { promise }]) => results.get(id)?.promise === promise)
              .map(([id, { verdict }]) => [id, verdict] as const),
          );
          const now = new Map([...results].map(([id, { verdict }]) => [id, verdict] as const));
          const where = before.version === version ? "with this change" : "in this version";
          setChanged(changedAnswers(old, now, where));
        }
        setChecked({ graph, version, results });
      },
      (reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          reason instanceof TypeError || !(reason instanceof Error)
            ? "Could not reach the server. Check your connection, then try again."
            : reason.message,
        );
      },
    );
    return () => controller.abort();
  }, [graph, version, promises, attempt]);

  const forget = useCallback(() => {
    setChecked(nothing);
    setChanged("");
    setError("");
  }, []);

  return {
    /** The answer, and whether it is about the design and the sentence as they are now. */
    answerOf(promise: PromiseItem): { verdict: Verdict; old: boolean } | null {
      const result = checked.results.get(promise.id);
      if (result?.promise !== promise) return null;
      return { verdict: result.verdict, old: checked.graph !== graph };
    },
    error,
    changed,
    retry: () => setAttempt((count) => count + 1),
    forget,
    /** Forgets what changed, after the person has seen it. */
    seen: useCallback(() => setChanged(""), []),
  };
}

export type PromiseAnswers = ReturnType<typeof usePromises>;
