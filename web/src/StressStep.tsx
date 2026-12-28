import type { GraphData } from "./GraphView";
import { RequestMessage, type RequestState, type StressResult } from "./StudioSteps";

export type Question = "failure" | "compromise" | "traffic";
type Reach = {
  node_id: string;
  path: string[];
  steps: number;
  sensitivity: string;
  crosses_tool_gateway: boolean;
  crosses_approval_step: boolean;
};
type TrafficEffect = {
  node_id: string;
  path: string[];
  status: string;
  note: string;
  scaling_mode: string;
  buffer_warning: string | null;
  possible_receivers: { node_id: string; depends_on: string }[];
};
export type Answer =
  | { kind: "failure"; data: StressResult }
  | { kind: "compromise"; data: { reachable: Reach[]; limits: string[] } }
  | {
      kind: "traffic";
      data: { affected: TrafficEffect[]; assumption: string; multiplier: number };
    };

export function StressStep({
  graph,
  question,
  onQuestion,
  failureType,
  failureValue,
  onFailureType,
  onFailureValue,
  multiplier,
  onMultiplier,
  onStress,
  onReceiver,
  onSelect,
  stress,
  request,
}: {
  graph: GraphData | null;
  question: Question;
  onQuestion: (value: Question) => void;
  failureType: "node" | "zone" | "region";
  failureValue: string;
  onFailureType: (value: "node" | "zone" | "region") => void;
  onFailureValue: (value: string) => void;
  multiplier: string;
  onMultiplier: (value: string) => void;
  onStress: () => void;
  onReceiver: (id: string) => void;
  onSelect: (id: string) => void;
  stress: Answer | null;
  request: RequestState;
}) {
  const hasZones = !!graph?.nodes.some((node) => node.zones?.length);
  const byId = new Map(graph?.nodes.map((node) => [node.id, node.name]));
  const name = (id: string) => `${byId.get(id) ?? id} (${id})`;
  const entries = stress
    ? stress.kind === "compromise"
      ? stress.data.reachable
      : stress.data.affected
    : [];
  return (
    <section className="studio-step stress-step" aria-labelledby="stress-title">
      <h3 id="stress-title">Test your system</h3>
      {!graph?.nodes.length && <p>Capture a graph with components first.</p>}
      <label htmlFor="question">Question</label>
      <select
        id="question"
        value={question}
        onChange={(event) => onQuestion(event.target.value as Question)}
      >
        <option value="failure">What fails?</option>
        <option value="compromise">What can an attacker reach?</option>
        <option value="traffic">What if traffic grows?</option>
      </select>
      {question === "failure" && (
        <>
          <label htmlFor="failure-type">Fail a</label>
          <select
            id="failure-type"
            value={failureType}
            aria-describedby={!hasZones ? "zone-unavailable" : undefined}
            onChange={(event) => onFailureType(event.target.value as typeof failureType)}
          >
            <option value="node">Node</option>
            <option value="zone" disabled={!hasZones}>
              Zone
            </option>
            <option value="region">Region</option>
          </select>
          {!hasZones && (
            <p id="zone-unavailable">Zone failures need zone information in the graph.</p>
          )}
        </>
      )}
      <label htmlFor="failure-value">
        {question !== "failure" || failureType === "node"
          ? "Component"
          : failureType === "zone"
            ? "Zone name"
            : "Region name"}
      </label>
      {question !== "failure" || failureType === "node" ? (
        <select
          id="failure-value"
          value={failureValue || graph?.nodes[0]?.id || ""}
          onChange={(event) => onFailureValue(event.target.value)}
        >
          {!graph?.nodes.length && <option value="">No components</option>}
          {graph?.nodes.map((node) => (
            <option key={node.id} value={node.id}>
              {node.name} ({node.id})
            </option>
          ))}
        </select>
      ) : (
        <input
          id="failure-value"
          value={failureValue}
          onChange={(event) => onFailureValue(event.target.value)}
        />
      )}
      {question === "traffic" && (
        <>
          <label htmlFor="multiplier">Traffic multiplier</label>
          <input
            id="multiplier"
            type="number"
            min="1.01"
            max="1000"
            step="any"
            value={multiplier}
            onChange={(event) => onMultiplier(event.target.value)}
          />
          <p>Greater than 1 and at most 1,000.</p>
        </>
      )}
      <button
        className="primary-action"
        type="button"
        disabled={
          !graph?.nodes.length ||
          (question === "traffic" &&
            (!Number.isFinite(Number(multiplier)) ||
              Number(multiplier) <= 1 ||
              Number(multiplier) > 1000))
        }
        onClick={onStress}
      >
        {question === "failure"
          ? "Test failure"
          : question === "compromise"
            ? "Test reach"
            : "Test traffic"}
      </button>
      <RequestMessage request={request} />
      {stress && (
        <>
          {stress.kind === "failure" && (
            <p>
              {stress.data.affected_count} affected; {stress.data.unaffected_count} unaffected;{" "}
              {stress.data.unknown.length} with unknown location. Select a component for its path.
            </p>
          )}
          {stress.kind === "compromise" && (
            <div>
              <h4>Limits</h4>
              <ul>
                {stress.data.limits.map((limit) => (
                  <li key={limit}>{limit}</li>
                ))}
              </ul>
            </div>
          )}
          {stress.kind === "traffic" && (
            <div>
              <h4>Assumption</h4>
              <p>{stress.data.assumption}</p>
            </div>
          )}
          <h4>Results in server order</h4>
          {entries.length === 0 ? (
            <p>No components returned.</p>
          ) : (
            <ol>
              {entries.map((entry) => (
                <li key={entry.node_id}>
                  <button type="button" onClick={() => onSelect(entry.node_id)}>
                    {name(entry.node_id)}
                  </button>
                  {"status" in entry && (
                    <p>
                      {entry.status.replaceAll("_", " ")}
                      {"note" in entry && <> — {entry.note}</>}
                    </p>
                  )}
                  {"sensitivity" in entry && (
                    <p>
                      Sensitivity: {entry.sensitivity.replaceAll("_", " ")}; steps: {entry.steps}
                      {"; "}tool gateway: {entry.crosses_tool_gateway ? "yes" : "no"}; approval
                      step: {entry.crosses_approval_step ? "yes" : "no"}
                    </p>
                  )}
                  <p>Path: {entry.path.map(name).join(" → ")}</p>
                  {"buffer_warning" in entry && entry.buffer_warning && (
                    <p>{entry.buffer_warning}</p>
                  )}
                  {"possible_receivers" in entry && entry.possible_receivers.length > 0 && (
                    <div>
                      Possible receivers:
                      <ul>
                        {entry.possible_receivers.map((receiver) => (
                          <li key={receiver.node_id}>
                            {name(receiver.node_id)} depends on {name(receiver.depends_on)}{" "}
                            <button type="button" onClick={() => onReceiver(receiver.node_id)}>
                              Test traffic from {name(receiver.node_id)}
                            </button>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </section>
  );
}
