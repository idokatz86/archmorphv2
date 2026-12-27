import {
  Background,
  Controls,
  type Edge,
  Handle,
  type Node,
  type NodeChangeset,
  type NodeProps,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
} from "@xyflow/react";
import dagre from "dagre";
import { useMemo, useState } from "react";
import "./GraphView.css";
import "@xyflow/react/dist/style.css";

type EvidenceStatus = "observed" | "inferred" | "stated";
type Provider = "aws" | "azure" | "gcp" | "other";

type Evidence = {
  source: string;
  status: EvidenceStatus;
};

export type GraphNode = {
  id: string;
  name: string;
  kind: string;
  provider: Provider;
  region: string | null;
  zones?: string[];
  evidence: Evidence;
};

export type GraphConnection = {
  id: string;
  source: string;
  target: string;
  evidence: Evidence;
};

export type GraphData = {
  nodes: GraphNode[];
  connections: GraphConnection[];
};

export type NodeAnnotation = {
  verdict?: string;
  differences?: string[];
  status?: "failed" | "degraded";
  unknown?: boolean;
  path?: string[];
  result?: string;
  note?: string;
};

type GraphNodeData = {
  label: string;
  kind: string;
  provider: string;
  region: string;
  status: EvidenceStatus;
  annotation?: NodeAnnotation;
};

type FlowNode = Node<GraphNodeData, "service">;

const providers: Provider[] = ["aws", "azure", "gcp", "other"];
const statuses: EvidenceStatus[] = ["observed", "inferred", "stated"];
const nodeWidth = 224;
const nodeHeight = 166;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function hasOnlyKeys(value: Record<string, unknown>, keys: string[]) {
  return Object.keys(value).every((key) => keys.includes(key));
}

function isEvidence(value: unknown): value is Evidence {
  return (
    isRecord(value) &&
    hasOnlyKeys(value, ["source", "status"]) &&
    typeof value.source === "string" &&
    value.source.trim().length > 0 &&
    statuses.includes(value.status as EvidenceStatus)
  );
}

export function isGraph(value: unknown): value is GraphData {
  if (
    !isRecord(value) ||
    !hasOnlyKeys(value, ["nodes", "connections"]) ||
    !Array.isArray(value.nodes) ||
    !Array.isArray(value.connections)
  ) {
    return false;
  }

  const ids = new Set<string>();
  const nodeIds = new Set<string>();
  for (const item of value.nodes) {
    if (
      !isRecord(item) ||
      !hasOnlyKeys(item, ["id", "name", "kind", "provider", "region", "zones", "evidence"]) ||
      typeof item.id !== "string" ||
      !item.id ||
      typeof item.name !== "string" ||
      !item.name.trim() ||
      typeof item.kind !== "string" ||
      !item.kind.trim() ||
      !providers.includes(item.provider as Provider) ||
      !(item.region === null || item.region === undefined || typeof item.region === "string") ||
      !(
        item.zones === undefined ||
        (Array.isArray(item.zones) &&
          item.zones.every((zone: unknown) => typeof zone === "string" && zone.trim().length > 0))
      ) ||
      !isEvidence(item.evidence) ||
      ids.has(item.id)
    ) {
      return false;
    }
    ids.add(item.id);
    nodeIds.add(item.id);
  }

  for (const item of value.connections) {
    if (
      !isRecord(item) ||
      !hasOnlyKeys(item, ["id", "source", "target", "evidence"]) ||
      typeof item.id !== "string" ||
      !item.id ||
      typeof item.source !== "string" ||
      typeof item.target !== "string" ||
      !nodeIds.has(item.source) ||
      !nodeIds.has(item.target) ||
      !isEvidence(item.evidence) ||
      ids.has(item.id)
    ) {
      return false;
    }
    ids.add(item.id);
  }

  return true;
}

function readable(value: string) {
  return value
    .replaceAll("_", " ")
    .replaceAll("-", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function readableProvider(provider: Provider) {
  if (provider === "aws") return "AWS";
  if (provider === "gcp") return "GCP";
  return readable(provider);
}

function ServiceNode({ data }: NodeProps<FlowNode>) {
  return (
    <div
      className={`graph-node evidence-${data.status} impact-${data.annotation?.status ?? (data.annotation?.unknown ? "unknown" : data.annotation?.result ? "result" : "none")}`}
    >
      <Handle type="target" position={Position.Left} aria-label="Incoming dependency" />
      <strong className="graph-node-name">{data.label}</strong>
      <span>{data.kind}</span>
      <span>
        {data.provider} · {data.region}
      </span>
      <span className="evidence-label">{readable(data.status)}</span>
      {data.annotation?.verdict && (
        <span className="result-label">◆ {readable(data.annotation.verdict)}</span>
      )}
      {data.annotation?.status && (
        <span className="result-label">
          {data.annotation.status === "failed" ? "✕" : "△"} {readable(data.annotation.status)}
        </span>
      )}
      {data.annotation?.unknown && <span className="result-label">? Unknown location</span>}
      {data.annotation?.result && (
        <span className="result-label">◆ {readable(data.annotation.result)}</span>
      )}
      <Handle type="source" position={Position.Right} aria-label="Outgoing dependency" />
    </div>
  );
}

const nodeTypes = { service: ServiceNode };

function layoutNodes(nodes: GraphNode[], connections: GraphConnection[]): FlowNode[] {
  const layout = new dagre.graphlib.Graph();
  const layoutIds = new Map(nodes.map((node, index) => [node.id, String(index)]));
  layout.setDefaultEdgeLabel(() => ({}));
  layout.setGraph({ rankdir: "LR", nodesep: 36, ranksep: 76 });

  for (const node of nodes) {
    layout.setNode(layoutIds.get(node.id) as string, { width: nodeWidth, height: nodeHeight });
  }
  for (const connection of connections) {
    layout.setEdge(
      layoutIds.get(connection.source) as string,
      layoutIds.get(connection.target) as string,
    );
  }
  dagre.layout(layout);

  return nodes.map((node) => {
    const position = layout.node(layoutIds.get(node.id) as string);
    return {
      id: node.id,
      type: "service",
      position: {
        x: position.x - nodeWidth / 2,
        y: position.y - nodeHeight / 2,
      },
      width: nodeWidth,
      height: nodeHeight,
      data: {
        label: node.name,
        kind: node.kind,
        provider: readableProvider(node.provider),
        region: node.region ?? "Region not specified",
        status: node.evidence.status,
      },
      className: `evidence-${node.evidence.status}`,
    };
  });
}

function GraphCanvas({
  nodes,
  edges,
  onSelect,
}: {
  nodes: FlowNode[];
  edges: Edge[];
  onSelect: (id: string | null) => void;
}) {
  const { fitView } = useReactFlow();
  function onNodesChange(changes: NodeChangeset<FlowNode>) {
    const selectionChanges = changes.getByType("select");
    const selected = selectionChanges.find((change) => change.selected);
    if (selected) {
      onSelect(selected.id);
    } else if (
      selectionChanges.some(
        (change) =>
          !change.selected && nodes.some((node) => node.id === change.id && node.selected),
      )
    ) {
      onSelect(null);
    }
  }

  return (
    <div className="graph-canvas-wrap">
      <button
        className="fit-graph-button"
        type="button"
        onClick={() => void fitView({ padding: 0.2 })}
      >
        Zoom to fit
      </button>
      <section className="graph-canvas" aria-label="Architecture graph">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          nodesFocusable
          nodesDraggable={false}
          nodesConnectable={false}
          edgesFocusable={false}
          minZoom={0.00001}
          fitView
          onNodesChange={onNodesChange}
          onNodeClick={(_event, node) => onSelect(node.id)}
          proOptions={{ hideAttribution: true }}
        >
          <Background />
          <Controls showInteractive={false} />
        </ReactFlow>
      </section>
    </div>
  );
}

const noAnnotations: Record<string, NodeAnnotation> = {};

export function GraphView({
  graph,
  annotations = noAnnotations,
  initialSelectedId = null,
}: {
  graph: unknown;
  annotations?: Record<string, NodeAnnotation>;
  initialSelectedId?: string | null;
}) {
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(initialSelectedId);
  const valid = isGraph(graph);
  const graphData: GraphData = valid ? graph : { nodes: [], connections: [] };

  const normalizedQuery = query.trim().toLocaleLowerCase();
  const visibleGraphNodes = useMemo(
    () =>
      graphData.nodes.filter(
        (node) =>
          !normalizedQuery ||
          node.name.toLocaleLowerCase().includes(normalizedQuery) ||
          node.kind.toLocaleLowerCase().includes(normalizedQuery) ||
          readable(node.kind).toLocaleLowerCase().includes(normalizedQuery),
      ),
    [graphData.nodes, normalizedQuery],
  );
  const visibleIds = useMemo(
    () => new Set(visibleGraphNodes.map((node) => node.id)),
    [visibleGraphNodes],
  );
  const visibleConnections = useMemo(
    () =>
      graphData.connections.filter(
        (connection) => visibleIds.has(connection.source) && visibleIds.has(connection.target),
      ),
    [graphData.connections, visibleIds],
  );
  const selectedNode = graphData.nodes.find(
    (node) => node.id === selectedId && visibleIds.has(node.id),
  );
  const dependents = selectedNode
    ? graphData.connections.filter((connection) => connection.target === selectedNode.id)
    : [];
  const dependencies = selectedNode
    ? graphData.connections.filter((connection) => connection.source === selectedNode.id)
    : [];
  const nodeById = new Map(graphData.nodes.map((node) => [node.id, node]));

  const layout = useMemo(
    () => layoutNodes(visibleGraphNodes, visibleConnections),
    [visibleGraphNodes, visibleConnections],
  );
  const flowNodes = useMemo(
    () =>
      layout.map((node) => ({
        ...node,
        selected: node.id === selectedId,
        data: { ...node.data, annotation: annotations[node.id] },
      })),
    [layout, selectedId, annotations],
  );
  const flowEdges = visibleConnections.map((connection) => ({
    id: connection.id,
    source: connection.source,
    target: connection.target,
    type: "smoothstep" as const,
    label: readable(connection.evidence.status),
    labelStyle: { fontSize: 11 },
    labelBgStyle: { fill: "var(--color-surface)", fillOpacity: 0.95 },
    style: {
      stroke: "var(--color-accent)",
      strokeDasharray: connection.evidence.status === "observed" ? undefined : "5 4",
    },
    ariaLabel: `${readable(connection.evidence.status)} connection`,
  }));

  if (!valid) {
    return (
      <section className="graph-view" aria-label="Architecture graph">
        <p className="graph-message" role="alert">
          This graph is invalid. Check that nodes, evidence, and connection endpoints match the
          graph format.
        </p>
      </section>
    );
  }

  if (graphData.nodes.length === 0) {
    return (
      <section className="graph-view" aria-label="Architecture graph">
        <p className="graph-message">
          This graph is empty. Add components and connections to explore it.
        </p>
      </section>
    );
  }

  return (
    <section className="graph-view" aria-label="Architecture graph explorer">
      <div className="graph-toolbar">
        <label htmlFor="graph-search">Search by name or kind</label>
        <input
          id="graph-search"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="For example, database"
        />
        <p className="graph-count" aria-live="polite">
          {visibleGraphNodes.length} of {graphData.nodes.length} components
        </p>
      </div>

      {visibleGraphNodes.length > 0 ? (
        <ReactFlowProvider>
          <GraphCanvas nodes={flowNodes} edges={flowEdges} onSelect={setSelectedId} />
        </ReactFlowProvider>
      ) : (
        <p className="graph-message">No components match “{query}”. Try another name or kind.</p>
      )}

      {selectedNode ? (
        <aside className="node-details" aria-live="polite" aria-labelledby="selected-node-title">
          <div className="details-heading">
            <h3 id="selected-node-title">{selectedNode.name}</h3>
            <button
              type="button"
              onClick={() => setSelectedId(null)}
              aria-label="Close component details"
            >
              Close
            </button>
          </div>
          <p>
            {selectedNode.kind} · {readableProvider(selectedNode.provider)} ·{" "}
            {selectedNode.region ?? "Region not specified"}
          </p>
          <p>
            Evidence: <strong>{readable(selectedNode.evidence.status)}</strong> —{" "}
            {selectedNode.evidence.source}
          </p>
          {annotations[selectedNode.id]?.verdict && (
            <p>
              Verdict: <strong>{readable(annotations[selectedNode.id]?.verdict ?? "")}</strong>
            </p>
          )}
          {!!annotations[selectedNode.id]?.differences?.length && (
            <div>
              <h4>Differences</h4>
              <ul>
                {annotations[selectedNode.id]?.differences?.map((difference) => (
                  <li key={difference}>{difference}</li>
                ))}
              </ul>
            </div>
          )}
          {annotations[selectedNode.id]?.status && (
            <p>
              Failure impact:{" "}
              <strong>{readable(annotations[selectedNode.id]?.status ?? "")}</strong>
            </p>
          )}
          {annotations[selectedNode.id]?.unknown && (
            <p>Location unknown: the impact of a location failure cannot be fully determined.</p>
          )}
          {!!annotations[selectedNode.id]?.path?.length && (
            <p>
              {annotations[selectedNode.id]?.result ? "Path: " : "Failure path: "}
              {annotations[selectedNode.id]?.path
                ?.map((id) => {
                  const node = nodeById.get(id);
                  return node ? `${node.name} (${id})` : id;
                })
                .join(" → ")}
            </p>
          )}
          {annotations[selectedNode.id]?.result && (
            <p>Result: {readable(annotations[selectedNode.id]?.result ?? "")}</p>
          )}
          {annotations[selectedNode.id]?.note && <p>Note: {annotations[selectedNode.id]?.note}</p>}
          <div className="dependency-lists">
            <div>
              <h4>Depends on</h4>
              {dependencies.length ? (
                <ul>
                  {dependencies.map((connection) => (
                    <li key={connection.id}>{nodeById.get(connection.target)?.name}</li>
                  ))}
                </ul>
              ) : (
                <p>None</p>
              )}
            </div>
            <div>
              <h4>Used by</h4>
              {dependents.length ? (
                <ul>
                  {dependents.map((connection) => (
                    <li key={connection.id}>{nodeById.get(connection.source)?.name}</li>
                  ))}
                </ul>
              ) : (
                <p>None</p>
              )}
            </div>
          </div>
        </aside>
      ) : (
        <p className="selection-hint">Select a component to see its evidence and dependencies.</p>
      )}

      <details className="graph-table-details">
        <summary>View the same graph as tables</summary>
        <div className="graph-tables">
          <table>
            <caption>Components</caption>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Kind</th>
                <th scope="col">Provider</th>
                <th scope="col">Region</th>
                <th scope="col">Evidence</th>
                {Object.keys(annotations).length > 0 && <th scope="col">Results</th>}
              </tr>
            </thead>
            <tbody>
              {visibleGraphNodes.map((node) => (
                <tr key={node.id}>
                  <th scope="row">
                    <button
                      type="button"
                      className="table-select"
                      aria-pressed={selectedId === node.id}
                      onClick={() => setSelectedId(node.id)}
                    >
                      {node.name}
                    </button>
                  </th>
                  <td>{node.kind}</td>
                  <td>{readableProvider(node.provider)}</td>
                  <td>{node.region ?? "Region not specified"}</td>
                  <td>
                    {readable(node.evidence.status)} — {node.evidence.source}
                  </td>
                  {Object.keys(annotations).length > 0 && (
                    <td>
                      {annotations[node.id]?.verdict && (
                        <div>Verdict: {readable(annotations[node.id]?.verdict ?? "")}</div>
                      )}
                      {annotations[node.id]?.differences?.map((difference) => (
                        <div key={difference}>{difference}</div>
                      ))}
                      {annotations[node.id]?.status && (
                        <div>Impact: {readable(annotations[node.id]?.status ?? "")}</div>
                      )}
                      {annotations[node.id]?.unknown && <div>Unknown location</div>}
                      {annotations[node.id]?.result && (
                        <div>Result: {readable(annotations[node.id]?.result ?? "")}</div>
                      )}
                      {annotations[node.id]?.note && <div>Note: {annotations[node.id]?.note}</div>}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          <table>
            <caption>Connections</caption>
            <thead>
              <tr>
                <th scope="col">From</th>
                <th scope="col">To</th>
                <th scope="col">Evidence</th>
              </tr>
            </thead>
            <tbody>
              {visibleConnections.map((connection) => (
                <tr key={connection.id}>
                  <td>{nodeById.get(connection.source)?.name}</td>
                  <td>{nodeById.get(connection.target)?.name}</td>
                  <td>
                    {readable(connection.evidence.status)} — {connection.evidence.source}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}
