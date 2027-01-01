import {
  Background,
  BaseEdge,
  type BuiltInEdge,
  ControlButton,
  Controls,
  type Edge,
  type EdgeProps,
  getNodesBounds,
  Handle,
  MarkerType,
  type Node,
  type NodeChangeset,
  type NodeHandle,
  type NodeProps,
  Position,
  ReactFlow,
  ReactFlowProvider,
  type SmoothStepPathOptions,
  useReactFlow,
  useViewport,
  ViewportPortal,
} from "@xyflow/react";
import dagre from "dagre";
import { Maximize, X } from "lucide-react";
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { readableName, type TagKind, type Tone, tagIcons, tagInfo } from "./answers";
import { CorrectLinks, type LinkChange } from "./CorrectLinks";
import { CorrectPart } from "./CorrectPart";
import "./GraphView.css";
import "@xyflow/react/dist/style.css";
import { type AreaBox, arrowSize, hasAreas, layoutAreas, routeAreas } from "./areas";
import {
  type CapabilityKind,
  type Catalog,
  type CatalogMatch,
  type Correction,
  capabilityIcons,
  capabilityLabels,
  capabilityMap,
  type EvidenceStatus,
  evidenceWords,
  type GraphConnection,
  type GraphData,
  type GraphNode,
  type GraphPanelMode,
  type HighlightPath,
  isGraph,
  type LinkCorrections,
  linkSentence,
  type Mark,
  markWords,
  type NodeAnnotation,
  PartIcon,
  PartMarks,
  PartProduct,
  productOf,
  readable,
  readableProvider,
  specificIcons,
  verdictBadges,
} from "./graph";
import { type Point, roundedPath, wrapLayout } from "./wrap";

export type {
  Catalog,
  CatalogMatch,
  GraphConnection,
  GraphData,
  GraphNode,
  GraphPanelMode,
  HighlightPath,
  NodeAnnotation,
} from "./graph";
export { isGraph, PartIcon, PartProduct };

const noLinkCorrections: LinkCorrections = {};

type GraphNodeData = {
  label: string;
  name: string;
  kind: string;
  provider: string;
  region: string;
  status: EvidenceStatus;
  capability: CapabilityKind;
  capabilityName?: string;
  productIcon?: string;
  serviceName: string | null;
  dimmed?: boolean;
  annotation?: NodeAnnotation;
  marks?: Mark[];
};

type FlowNode = Node<GraphNodeData, "service">;

const nodeWidth = 224;
const nodeHeight = 80;
const phoneNodeWidth = 192;
const phoneColumnGap = 40;
const phoneBlockGap = 56;
// Room kept free on a desktop fit for the menu, the Save bar, the dock and the zoom controls.
const fitPadding = { top: 88, right: 24, bottom: 96, left: 24 };
// Areas are larger than the parts in them.
const areaFitPadding = { top: 128, right: 44, bottom: 112, left: 44 };

function ServiceNode({ data }: NodeProps<FlowNode>) {
  const Icon = specificIcons[data.capabilityName ?? ""] ?? capabilityIcons[data.capability];
  const tag = data.annotation?.tag ? tagInfo[data.annotation.tag] : undefined;
  const TagIcon = data.annotation?.tag ? tagIcons[data.annotation.tag] : undefined;
  const [brokenIcon, setBrokenIcon] = useState<string>();
  const productIcon = data.productIcon === brokenIcon ? undefined : data.productIcon;
  const verdict = data.annotation?.verdict;
  const VerdictIcon = verdict ? verdictBadges[verdict]?.icon : undefined;
  return (
    <div
      className={`graph-node capability-${data.capability}${tag ? ` impact-${tag.tone}` : ""}${data.dimmed ? " impact-dimmed" : ""}`}
    >
      <Handle
        id="left-target"
        type="target"
        position={Position.Left}
        aria-label="Incoming dependency"
      />
      <Handle
        id="right-target"
        type="target"
        position={Position.Right}
        aria-label="Incoming dependency"
      />
      <div className="graph-node-main">
        {productIcon ? (
          <img
            className="product-icon"
            src={productIcon}
            alt=""
            draggable={false}
            onError={() => setBrokenIcon(productIcon)}
          />
        ) : (
          <span className="capability-tile">
            <Icon size={20} aria-hidden="true" focusable="false" />
          </span>
        )}
        <span className="graph-node-copy">
          <strong className="graph-node-name" dir="auto" title={data.label}>
            {data.label}
          </strong>
          <span className="graph-node-kind" dir="auto">
            {data.serviceName ?? data.kind}
          </span>
        </span>
      </div>
      <PartMarks marks={data.marks} />
      {tag && TagIcon ? (
        <span className={`part-tag tag-${tag.tone}`}>
          <TagIcon size={14} aria-hidden="true" focusable="false" />
          {tag.label}
        </span>
      ) : (
        verdict &&
        VerdictIcon && (
          <span className={`verdict-badge verdict-${verdictBadges[verdict]?.tone}`}>
            <VerdictIcon size={14} aria-hidden="true" focusable="false" />
            {verdictBadges[verdict]?.label}
          </span>
        )
      )}
      <Handle
        id="left-source"
        type="source"
        position={Position.Left}
        aria-label="Outgoing dependency"
      />
      <Handle
        id="right-source"
        type="source"
        position={Position.Right}
        aria-label="Outgoing dependency"
      />
    </div>
  );
}

const nodeTypes = { service: ServiceNode };

/** The marks of a part for its name on the picture, such as ", sensitive, way out". */
function marksText(part?: GraphNode) {
  return (part?.marks ?? [])
    .map((mark) => `, ${markWords[mark.name].toLocaleLowerCase()}`)
    .join("");
}

// On phones, a line between the two columns stays in the gap. A line within one column runs
// along that column's outer side, each in its own lane, so it never passes behind a card.
function route(
  vertical: boolean,
  sourceX: number,
  targetX: number,
  lanes: { left: number; right: number },
):
  | { sourceHandle: string; targetHandle: string; type: "default" }
  | {
      sourceHandle: string;
      targetHandle: string;
      type: "smoothstep";
      pathOptions: SmoothStepPathOptions;
    } {
  if (!vertical || sourceX < targetX) {
    return { sourceHandle: "right-source", targetHandle: "left-target", type: "default" };
  }
  if (sourceX > targetX) {
    return { sourceHandle: "left-source", targetHandle: "right-target", type: "default" };
  }
  const side = sourceX === 0 ? "left" : "right";
  const lane = lanes[side]++;
  return {
    sourceHandle: `${side}-source`,
    targetHandle: `${side}-target`,
    type: "smoothstep",
    // At most six lanes, so that a line never reaches the next column.
    pathOptions: { offset: 16 + (lane % 6) * 8, borderRadius: 12 },
  };
}

type RoutedEdge = Edge<{ points: Point[] }, "routed">;

// A line along a route worked out with the layout, for columns spread over several columns.
function RoutedLine({ data, markerEnd, style, interactionWidth }: EdgeProps<RoutedEdge>) {
  return (
    <BaseEdge
      path={roundedPath(data?.points ?? [])}
      markerEnd={markerEnd}
      style={style}
      interactionWidth={interactionWidth}
    />
  );
}

const edgeTypes = { routed: RoutedLine };

/** Without these, React Flow measures every card after each update and at times draws no lines. */
function fixedHandles(width: number): NodeHandle[] {
  const size = 6;
  return (["source", "target"] as const).flatMap((type) =>
    [Position.Left, Position.Right].map((position) => ({
      id: `${position}-${type}`,
      type,
      position,
      x: (position === Position.Left ? 0 : width) - size / 2,
      y: (nodeHeight - size) / 2,
      width: size,
      height: size,
    })),
  );
}

const panelWidth = 400;
/** The room that a second line of marks takes below a card, beyond the usual gap. */
const markRoom = 12;

function layoutNodes(
  nodes: GraphNode[],
  connections: GraphConnection[],
  vertical: boolean,
): { nodes: FlowNode[]; routes: Map<string, Point[]>; areas: AreaBox[] } {
  const roomDown = Math.max(1, window.innerHeight - fitPadding.top - fitPadding.bottom);
  const roomAcross = Math.max(1, window.innerWidth - fitPadding.left - fitPadding.right);
  const aspect = roomAcross / roomDown;
  const card = { width: vertical ? phoneNodeWidth : nodeWidth, height: nodeHeight };
  // Two marks or more may take a second line below a narrow card, which needs the wider gap.
  const twoLines = nodes.some((node) => (node.marks?.length ?? 0) > 1);
  const areas = hasAreas(nodes)
    ? layoutAreas(
        nodes,
        connections,
        card,
        // A design is mostly read beside its open panel.
        Math.max(roomAcross / 2, roomAcross - panelWidth) / roomDown,
        vertical,
        twoLines ? markRoom : 0,
      )
    : null;

  const layout = new dagre.graphlib.Graph();
  const layoutIds = new Map(nodes.map((node, index) => [node.id, String(index)]));
  layout.setDefaultEdgeLabel(() => ({}));
  layout.setGraph({ rankdir: "LR", nodesep: vertical && !twoLines ? 24 : 36, ranksep: 76 });

  for (const node of nodes) {
    layout.setNode(layoutIds.get(node.id) as string, { width: nodeWidth, height: nodeHeight });
  }
  for (const connection of connections) {
    layout.setEdge(
      layoutIds.get(connection.source) as string,
      layoutIds.get(connection.target) as string,
    );
  }
  // A design in areas has its own places, so the usual layout is not needed.
  if (!areas) dagre.layout(layout);

  // Phones fold the left-to-right ranks into two columns: even ranks on the left and odd ranks
  // on the right, two ranks per block. Lines then cross the gap between the columns instead of
  // passing behind cards.
  const centers = nodes.map((node) => layout.node(layoutIds.get(node.id) as string));
  const ranks = [...new Set(centers.map((center) => Math.round(center.x)))].sort((a, b) => a - b);
  const rankOf = (index: number) => ranks.indexOf(Math.round(centers[index]?.x ?? 0));
  const blockTops: number[] = [];
  const blockBottoms: number[] = [];
  centers.forEach((center, index) => {
    const block = Math.floor(rankOf(index) / 2);
    blockTops[block] = Math.min(blockTops[block] ?? Infinity, center.y - nodeHeight / 2);
    blockBottoms[block] = Math.max(blockBottoms[block] ?? -Infinity, center.y + nodeHeight / 2);
  });
  const blockOffsets: number[] = [];
  let nextTop = 0;
  for (let block = 0; block < blockTops.length; block += 1) {
    blockOffsets[block] = nextTop - (blockTops[block] ?? 0);
    nextTop += (blockBottoms[block] ?? 0) - (blockTops[block] ?? 0) + phoneBlockGap;
  }

  // Very tall columns are spread over several columns, so the picture fits the window.
  const wrapped =
    vertical || areas
      ? null
      : wrapLayout(
          new Map(nodes.map((node, index) => [node.id, centers[index] ?? { x: 0, y: 0 }])),
          connections,
          aspect,
          { width: nodeWidth, height: nodeHeight },
        );

  const width = vertical ? phoneNodeWidth : nodeWidth;
  const flowNodes: FlowNode[] = nodes.map((node, index) => {
    const position = centers[index] ?? { x: 0, y: 0 };
    const rank = rankOf(index);
    return {
      id: node.id,
      type: "service",
      position:
        areas?.positions.get(node.id) ??
        (vertical
          ? {
              x: (rank % 2) * (phoneNodeWidth + phoneColumnGap),
              y: position.y - nodeHeight / 2 + (blockOffsets[Math.floor(rank / 2)] ?? 0),
            }
          : (wrapped?.positions.get(node.id) ?? {
              x: position.x - nodeWidth / 2,
              y: position.y - nodeHeight / 2,
            })),
      width,
      height: nodeHeight,
      // React Flow also waits for this before it fits the view.
      measured: { width, height: nodeHeight },
      handles: fixedHandles(width),
      data: {
        label: readableName(node.name),
        name: node.name,
        kind: node.kind,
        provider: readableProvider(node.provider),
        region: node.region ?? "Region not specified",
        status: node.evidence.status,
        capability: "other",
        serviceName: null,
        marks: node.marks,
      },
      ariaLabel: `${readableName(node.name)}, ${readable(node.kind)}, ${capabilityLabels.other}${node.evidence.status === "observed" ? "" : `, ${readable(node.evidence.status)}`}`,
      className: `evidence-${node.evidence.status}`,
    };
  });
  return {
    nodes: flowNodes,
    routes: areas
      ? routeAreas(areas.positions, areas.boxes, connections, card)
      : (wrapped?.routes ?? new Map()),
    areas: areas?.boxes ?? [],
  };
}

const ariaLabels = {
  "node.a11yDescription.default":
    "Press Enter or Space to open this part. Use the arrow keys to move to the nearest part in that direction.",
  "node.a11yDescription.keyboardDisabled": "Press Enter or Space to open this part.",
  "node.a11yDescription.ariaLiveMessage": () => "",
  "edge.a11yDescription.default": "A connection between two parts.",
};

const arrowDirections: Record<string, { x: number; y: number }> = {
  ArrowLeft: { x: -1, y: 0 },
  ArrowRight: { x: 1, y: 0 },
  ArrowUp: { x: 0, y: -1 },
  ArrowDown: { x: 0, y: 1 },
};

// The nearest part in a direction: ahead of the current part, preferring parts close to the line.
function nearestNode(nodes: FlowNode[], from: FlowNode, direction: { x: number; y: number }) {
  const center = (node: FlowNode) => ({
    x: node.position.x + (node.width ?? nodeWidth) / 2,
    y: node.position.y + nodeHeight / 2,
  });
  const start = center(from);
  let best: FlowNode | undefined;
  let bestScore = Infinity;
  for (const node of nodes) {
    if (node.id === from.id) continue;
    const point = center(node);
    const ahead = (point.x - start.x) * direction.x + (point.y - start.y) * direction.y;
    const aside = Math.abs((point.x - start.x) * direction.y - (point.y - start.y) * direction.x);
    if (ahead < 1) continue;
    const score = ahead + aside * 2;
    if (score < bestScore) {
      best = node;
      bestScore = score;
    }
  }
  return best;
}

function topInset(element: HTMLElement) {
  return Number.parseFloat(getComputedStyle(element).getPropertyValue("--graph-top-inset")) || 0;
}

// Below these zoom levels the details of a part, then its name, are too small to read.
const farZoom = 0.55;
const veryFarZoom = 0.3;

function zoomClass(zoom: number) {
  if (zoom < veryFarZoom) return " zoom-far zoom-very-far";
  if (zoom < farZoom) return " zoom-far";
  return "";
}

/** Reports the zoom bucket, so only this component re-renders while the canvas moves. */
function ZoomLevel({ onChange }: { onChange: (level: string) => void }) {
  const level = zoomClass(useViewport().zoom);
  useEffect(() => onChange(level), [level, onChange]);
  return null;
}

function GraphCanvas({
  nodes,
  edges,
  areas,
  onSelect,
  onPoint,
  onFocusPart,
  vertical,
  focusPath,
  onDraw,
}: {
  nodes: FlowNode[];
  edges: (BuiltInEdge | RoutedEdge)[];
  areas: AreaBox[];
  onSelect: (id: string | null) => void;
  /** The part under the pointer, if any. */
  onPoint: (id: string | null) => void;
  /** The part with the keyboard focus, if any. */
  onFocusPart: (id: string | null) => void;
  vertical: boolean;
  focusPath?: string[] | null;
  /** When set, a link can be drawn from one part to another. */
  onDraw?: (source: string, target: string) => void;
}) {
  const { fitView, getViewport, setViewport } = useReactFlow();
  const padding = areas.length ? areaFitPadding : fitPadding;
  const [zoomLevel, setZoomLevel] = useState("");
  const [canvasWidth, setCanvasWidth] = useState(0);
  const canvasRef = useRef<HTMLElement>(null);
  const previousSize = useRef<{ width: number; height: number } | null>(null);

  useEffect(() => {
    const canvasElement = canvasRef.current;
    if (!canvasElement) return;
    let frame = 0;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      const size = { width: entry.contentRect.width, height: entry.contentRect.height };
      const previous = previousSize.current;
      previousSize.current = size;
      setCanvasWidth(Math.round(size.width));
      if (
        !previous ||
        (Math.abs(previous.width - size.width) < 1 && Math.abs(previous.height - size.height) < 1)
      ) {
        return;
      }

      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const viewport = getViewport();
        const selected = nodes.find((node) => node.selected);
        if (!selected || !size.width || !size.height) return;
        const left = selected.position.x * viewport.zoom + viewport.x;
        const top = selected.position.y * viewport.zoom + viewport.y;
        const right = left + (selected.width ?? nodeWidth) * viewport.zoom;
        const bottom = top + nodeHeight * viewport.zoom;
        const margin = 24;
        const topMargin = Math.max(margin, topInset(canvasElement));
        const dx =
          left < margin
            ? margin - left
            : right > size.width - margin
              ? size.width - margin - right
              : 0;
        const dy =
          top < topMargin
            ? topMargin - top
            : bottom > size.height - margin
              ? size.height - margin - bottom
              : 0;
        if (!dx && !dy) return;
        const prefersReducedMotion =
          window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
        void setViewport(
          {
            x: viewport.x + dx,
            y: viewport.y + dy,
            zoom: viewport.zoom,
          },
          { duration: prefersReducedMotion ? 0 : 150 },
        );
      });
    });
    observer.observe(canvasElement);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [getViewport, nodes, setViewport]);

  // A design in areas is one picture, so it is shown whole beside any panel.
  const wholePicture =
    !vertical && areas.length > 0 && !nodes.some((node) => node.selected)
      ? JSON.stringify([canvasWidth, areas])
      : "";
  const shownPicture = useRef("");
  useEffect(() => {
    if (!wholePicture || shownPicture.current === wholePicture) return;
    shownPicture.current = wholePicture;
    void fitView({ padding, minZoom: 0.3, maxZoom: 1 });
  }, [fitView, padding, wholePicture]);

  const focusKey = focusPath?.join("\n") ?? "";
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!focusKey || !canvas) return;
    const prefersReducedMotion =
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    void fitView({
      nodes: focusKey.split("\n").map((id) => ({ id })),
      padding: vertical
        ? { top: `${topInset(canvas) + 16}px`, right: "16px", bottom: "16px", left: "16px" }
        : { top: "96px", right: "48px", bottom: "120px", left: "48px" },
      minZoom: 0.00001,
      maxZoom: 1,
      duration: prefersReducedMotion ? 0 : 200,
    });
  }, [fitView, focusKey, vertical]);

  const highlighted = nodes
    .filter((node) => node.data.annotation?.tag)
    .map((node) => node.id)
    .join("\n");
  const shownHighlight = useRef("");
  useEffect(() => {
    const canvas = canvasRef.current;
    if (shownHighlight.current === highlighted) return;
    shownHighlight.current = highlighted;
    if (!vertical || !highlighted || !canvas) return;
    const ids = new Set(highlighted.split("\n"));
    const affected = nodes.filter((node) => ids.has(node.id));
    const viewport = getViewport();
    const top = Math.min(...affected.map((node) => node.position.y)) * viewport.zoom + viewport.y;
    const bottom =
      Math.max(...affected.map((node) => node.position.y + nodeHeight)) * viewport.zoom +
      viewport.y;
    const visibleTop = topInset(canvas) + 16;
    if (top >= visibleTop && bottom <= canvas.clientHeight - 16) return;
    const prefersReducedMotion =
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    void setViewport(
      { ...viewport, y: viewport.y + visibleTop - top },
      { duration: prefersReducedMotion ? 0 : 150 },
    );
  }, [getViewport, highlighted, nodes, setViewport, vertical]);

  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    const direction = arrowDirections[event.key];
    if (!direction || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const current = (event.target as HTMLElement).closest(".react-flow__node");
    const from = nodes.find((node) => node.id === current?.getAttribute("data-id"));
    if (!from) return;
    event.preventDefault();
    const next = nearestNode(nodes, from, direction);
    for (const element of canvasRef.current?.querySelectorAll<HTMLElement>(".react-flow__node") ??
      []) {
      if (next && element.getAttribute("data-id") === next.id) element.focus();
    }
  }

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
    <div className={`graph-canvas-wrap${zoomLevel}${areas.length ? " has-areas" : ""}`}>
      <section
        ref={canvasRef}
        className="graph-canvas"
        aria-label="Your system"
        onKeyDown={onKeyDown}
        onFocus={(event) =>
          onFocusPart(
            (event.target as HTMLElement).closest(".react-flow__node")?.getAttribute("data-id") ??
              null,
          )
        }
        onBlur={() => onFocusPart(null)}
      >
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onNodeMouseEnter={(_event, node) => onPoint(node.id)}
          onNodeMouseLeave={() => onPoint(null)}
          nodesFocusable
          ariaLabelConfig={ariaLabels}
          nodesDraggable={false}
          nodesConnectable={!!onDraw}
          onConnect={({ source, target }) => onDraw?.(source, target)}
          edgesFocusable={false}
          // Lines stay behind the cards of a design, so that its names can be read.
          elevateNodesOnSelect={!areas.length}
          minZoom={0.00001}
          maxZoom={1}
          fitView={!vertical}
          fitViewOptions={{
            padding,
            minZoom: areas.length ? 0.3 : 0.7,
            maxZoom: 1,
          }}
          onInit={(instance) => {
            const canvas = canvasRef.current;
            const first = nodes.find((node) => node.selected) ?? nodes[0];
            if (vertical) {
              if (!canvas || !first) return;
              const nodeBounds = getNodesBounds(nodes);
              const lane = (side: string) => {
                const count = edges.filter(
                  (edge) => edge.sourceHandle === `${side}-source` && edge.type === "smoothstep",
                ).length;
                return count ? 24 + count * 10 : 0;
              };
              const bounds = areas.length
                ? { x: 0, y: 0, width: Math.max(...areas.map((area) => area.width)) }
                : {
                    x: nodeBounds.x - lane("left"),
                    y: nodeBounds.y,
                    width: nodeBounds.width + lane("left") + lane("right"),
                  };
              const zoom = Math.min(1, Math.max(0.7, (canvas.clientWidth - 32) / bounds.width));
              const top = first.selected ? first.position.y : bounds.y;
              void instance.setViewport({
                x: (canvas.clientWidth - bounds.width * zoom) / 2 - bounds.x * zoom,
                y: topInset(canvas) + 16 - top * zoom,
                zoom,
              });
              return;
            }
            void instance.fitView({ padding, minZoom: 0.7, maxZoom: 1 }).then(() => {
              if (!canvas || !first) return;
              const viewport = instance.getViewport();
              if (viewport.zoom > 0.701) return;
              const x = 48;
              const y = (canvas.clientHeight - nodeHeight * viewport.zoom) / 2;
              void instance.setViewport({
                x: x - first.position.x * viewport.zoom,
                y: y - first.position.y * viewport.zoom,
                zoom: viewport.zoom,
              });
            });
          }}
          onNodesChange={onNodesChange}
          onNodeClick={(_event, node) => onSelect(node.id)}
          proOptions={{ hideAttribution: true }}
        >
          <Background />
          <ZoomLevel onChange={setZoomLevel} />
          <ViewportPortal>
            {areas.map((area) => (
              <div
                key={area.name}
                className="graph-area"
                style={{
                  transform: `translate(${area.x}px, ${area.y}px)`,
                  width: area.width,
                  height: area.height,
                }}
              >
                <span dir="auto">{area.name}</span>
              </div>
            ))}
          </ViewportPortal>
          <Controls
            showInteractive={false}
            showFitView={false}
            orientation="horizontal"
            fitViewOptions={{ padding, minZoom: 0.00001, maxZoom: 1 }}
          >
            <ControlButton
              aria-label="Zoom to fit"
              title="Zoom to fit"
              onClick={() =>
                void fitView({
                  padding:
                    vertical && canvasRef.current
                      ? {
                          top: `${topInset(canvasRef.current) + 16}px`,
                          right: "16px",
                          bottom: "80px",
                          left: "16px",
                        }
                      : padding,
                  minZoom: 0.00001,
                  maxZoom: 1,
                })
              }
            >
              <Maximize aria-hidden="true" />
            </ControlButton>
          </Controls>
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
  panelMode,
  onNodeSelect,
  onPanelClose,
  paths,
  focusPath,
  onPick,
  onCatalog,
  onCorrect,
  links,
  onCorrectLink,
  whole = false,
}: {
  graph: unknown;
  annotations?: Record<string, NodeAnnotation>;
  initialSelectedId?: string | null;
  panelMode?: GraphPanelMode;
  onNodeSelect?: (node: GraphNode | null) => void;
  onPanelClose?: () => void;
  /** Paths of a shown answer. Parts and lines outside them are quieter. */
  paths?: HighlightPath[];
  /** One path chosen from an answer. The canvas shows only it and moves to it. */
  focusPath?: HighlightPath | null;
  /** When set, choosing a part picks it for a test instead of opening it. */
  onPick?: (id: string) => void;
  /** Receives the catalog once it is read, so other panels can show the same icons. */
  onCatalog?: (catalog: Catalog) => void;
  /** When set, a part can be corrected. `null` removes the correction of the part. */
  onCorrect?: (id: string, correction: Correction | null) => void;
  /** The links as they were read and the person's corrections of them. */
  links?: { reading: GraphConnection[]; corrections: LinkCorrections };
  /** When set, the links can be corrected. */
  onCorrectLink?: LinkChange;
  /** Shows every part, also those a search hides. The search is kept for later. */
  whole?: boolean;
}) {
  const [correcting, setCorrecting] = useState<string | null>(null);
  const [pointId, setPointId] = useState<string | null>(null);
  const [focusId, setFocusId] = useState<string | null>(null);
  const [drawn, setDrawn] = useState<{ source: string; target: string } | null>(null);
  const [query, setQuery] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const listHeadingRef = useRef<HTMLHeadingElement>(null);
  const [vertical, setVertical] = useState(
    () => window.matchMedia?.("(max-width: 700px)").matches ?? false,
  );
  const [selectedId, setSelectedId] = useState<string | null>(initialSelectedId);
  const selectedIdRef = useRef<string | null>(initialSelectedId);
  const [capabilities, setCapabilities] = useState<Map<string, CatalogMatch>>(() => new Map());
  const [catalogState, setCatalogState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    if (panelMode === "search") searchRef.current?.focus();
    if (panelMode === "list") listHeadingRef.current?.focus();
  }, [panelMode]);

  const detailsHeadingRef = useRef<HTMLHeadingElement>(null);
  const openedWithSelection = useRef(!!initialSelectedId && panelMode === "details");
  useEffect(() => {
    if (openedWithSelection.current) detailsHeadingRef.current?.focus();
    openedWithSelection.current = false;
  }, []);

  useEffect(() => {
    const media = window.matchMedia?.("(max-width: 700px)");
    if (!media) return;
    const update = () => setVertical(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    let active = true;
    void fetch("/api/catalog")
      .then((response) => {
        if (!response.ok) throw new Error("Catalog request failed");
        return response.json() as Promise<unknown>;
      })
      .then((payload: unknown) => {
        if (!active) return;
        const map = capabilityMap(payload);
        setCapabilities(map);
        setCatalogState(map.size ? "ready" : "error");
      })
      .catch(() => {
        if (active) setCatalogState("error");
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (catalogState === "ready") onCatalog?.(capabilities);
  }, [capabilities, catalogState, onCatalog]);

  const viewRef = useRef<HTMLElement>(null);
  const returnTo = useRef<string | null>(null);
  const focusPanel = useRef(false);

  function selectNode(id: string | null) {
    if (id && onPick) {
      onPick(id);
      return;
    }
    if (id) {
      returnTo.current = id;
      focusPanel.current = true;
    }
    if (selectedIdRef.current === id) {
      if (id) onNodeSelect?.(graphData.nodes.find((node) => node.id === id) ?? null);
      return;
    }
    selectedIdRef.current = id;
    setSelectedId(id);
    onNodeSelect?.(id ? (graphData.nodes.find((node) => node.id === id) ?? null) : null);
  }

  function closePanel() {
    selectNode(null);
    onPanelClose?.();
  }

  const valid = isGraph(graph);
  const graphData: GraphData = valid ? graph : { nodes: [], connections: [] };

  const normalizedQuery = whole ? "" : query.trim().toLocaleLowerCase();
  // A path chosen in an answer stays visible even when a search would hide its parts. So does the
  // open part, for example after it is renamed by a correction.
  const focusIds = focusPath?.path.join("\n") ?? "";
  const openPart = panelMode === "details" ? selectedId : null;
  const visibleGraphNodes = useMemo(() => {
    const keep = new Set(focusIds ? focusIds.split("\n") : []);
    if (openPart) keep.add(openPart);
    return graphData.nodes.filter(
      (node) =>
        !normalizedQuery ||
        keep.has(node.id) ||
        node.name.toLocaleLowerCase().includes(normalizedQuery) ||
        node.kind.toLocaleLowerCase().includes(normalizedQuery) ||
        readable(node.kind).toLocaleLowerCase().includes(normalizedQuery),
    );
  }, [graphData.nodes, normalizedQuery, focusIds, openPart]);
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
  const nodeById = useMemo(
    () => new Map(graphData.nodes.map((node) => [node.id, node])),
    [graphData],
  );
  const openId =
    (panelMode === undefined || panelMode === "details") && selectedNode ? selectedNode.id : null;
  const otherPanel = panelMode === "search" || panelMode === "list";

  // Enter on a part moves the focus into its panel. Closing the panel returns the focus to that
  // part, unless another panel took its place. React Flow blurs a part on Escape in the next
  // frame, so the focus is set again then.
  useEffect(() => {
    if (openId && focusPanel.current) {
      focusPanel.current = false;
      detailsHeadingRef.current?.focus();
      return;
    }
    if (openId || !returnTo.current) return;
    const id = returnTo.current;
    returnTo.current = null;
    if (otherPanel) return;
    const focusPart = () => {
      for (const element of viewRef.current?.querySelectorAll<HTMLElement>(".react-flow__node") ??
        []) {
        if (element.getAttribute("data-id") === id) element.focus();
      }
    };
    focusPart();
    const frame = requestAnimationFrame(() => {
      if (!document.activeElement || document.activeElement === document.body) focusPart();
    });
    return () => cancelAnimationFrame(frame);
  }, [openId, otherPanel]);

  const layout = useMemo(
    () => layoutNodes(visibleGraphNodes, visibleConnections, vertical),
    [visibleGraphNodes, visibleConnections, vertical],
  );
  const flowNodes = useMemo(
    () =>
      layout.nodes.map((node) => {
        const part = nodeById.get(node.id);
        const catalogMatch = part && productOf(capabilities, part);
        const capability = catalogMatch?.capability ?? "other";
        const subtitle = catalogMatch?.serviceName ?? node.data.kind;
        const badge = annotations[node.id]?.tag
          ? tagInfo[annotations[node.id]?.tag as TagKind]
          : verdictBadges[annotations[node.id]?.verdict ?? ""];
        return {
          ...node,
          selected: node.id === selectedId,
          data: {
            ...node.data,
            capability,
            capabilityName: catalogMatch?.capabilityName,
            productIcon: catalogMatch?.productIcon,
            serviceName: catalogMatch?.serviceName ?? null,
            annotation: annotations[node.id],
            dimmed: focusPath
              ? !focusPath.path.includes(node.id)
              : !!paths && !annotations[node.id]?.tag,
          },
          ariaLabel: `${readableName(node.data.name)}, ${subtitle}, ${capabilityLabels[capability]}${node.data.status === "observed" ? "" : `, ${readable(node.data.status)}`}${badge ? `, ${badge.label}` : ""}${marksText(part)}`,
        };
      }),
    [layout, selectedId, annotations, capabilities, paths, focusPath, nodeById],
  );
  const columnOf = new Map(layout.nodes.map((node) => [node.id, node.position.x]));
  const sideLanes = { left: 0, right: 0 };
  const severity: Record<Tone, number> = { good: 0, info: 1, warn: 2, bad: 3 };
  const hot = new Map<string, Tone>();
  for (const { path, tone } of focusPath ? [focusPath] : (paths ?? [])) {
    path.slice(1).forEach((id, index) => {
      const previous = path[index];
      for (const connection of visibleConnections) {
        if (
          (connection.source === id && connection.target === previous) ||
          (connection.source === previous && connection.target === id)
        ) {
          const current = hot.get(connection.id);
          if (!current || severity[tone] > severity[current]) hot.set(connection.id, tone);
        }
      }
    });
  }
  const toneColors: Record<Tone, string> = {
    bad: "var(--color-danger)",
    warn: "var(--color-warning)",
    good: "var(--color-good)",
    info: "var(--color-accent)",
  };
  const quiet = !!paths || !!focusPath;
  // In areas, the lines of the part under the pointer or with the focus stand out, otherwise
  // those of the open part.
  const hoverId = [pointId, focusId].find((id) => id && visibleIds.has(id));
  const shownId = layout.areas.length && hoverId ? hoverId : openId;
  // In areas, "runs in" is mostly clear from the picture. Its lines appear with the shown part,
  // and all of them in the whole view.
  const drawnConnections = layout.areas.length
    ? visibleConnections
        .filter(
          ({ id, kind, source, target }) =>
            whole ||
            kind !== "placed_in" ||
            hot.has(id) ||
            source === shownId ||
            target === shownId,
        )
        // Lines of the shown part are drawn last, so on top of the others.
        .sort(
          (a, b) =>
            Number(a.source === shownId || a.target === shownId) -
            Number(b.source === shownId || b.target === shownId),
        )
    : visibleConnections;
  const flowEdges: (BuiltInEdge | RoutedEdge)[] = drawnConnections.map((connection) => {
    const open = layout.areas.length > 0 && !!shownId;
    const ofOpen = connection.source === shownId || connection.target === shownId;
    const points = layout.routes.get(connection.id);
    const shape = points
      ? {
          type: "routed" as const,
          data: { points },
          sourceHandle: "right-source",
          targetHandle: "left-target",
        }
      : route(
          vertical || layout.areas.length > 0,
          columnOf.get(connection.source) ?? 0,
          columnOf.get(connection.target) ?? 0,
          sideLanes,
        );
    const color =
      toneColors[hot.get(connection.id) as Tone] ??
      (open && ofOpen ? "var(--color-accent)" : "var(--color-connection)");
    return {
      id: connection.id,
      source: connection.source,
      target: connection.target,
      ...shape,
      markerEnd: {
        type: MarkerType.ArrowClosed,
        color,
        // In areas, a fixed size that the routes leave room for.
        ...(layout.areas.length
          ? { width: arrowSize, height: arrowSize, markerUnits: "userSpaceOnUse" }
          : { width: 20, height: 20 }),
      },
      className: hot.has(connection.id) ? `edge-hot edge-${hot.get(connection.id)}` : undefined,
      style: {
        stroke: color,
        strokeWidth: hot.has(connection.id) ? 2.5 : undefined,
        opacity:
          (quiet && !hot.has(connection.id)) || (open && !ofOpen)
            ? 0.25
            : !quiet && !open && layout.areas.length
              ? 0.5
              : undefined,
        strokeDasharray: connection.evidence.status === "inferred" ? "5 4" : undefined,
      },
      ariaLabel: `${readable(connection.evidence.status)} connection from ${readableName(nodeById.get(connection.source)?.name ?? connection.source)} to ${readableName(nodeById.get(connection.target)?.name ?? connection.target)}`,
    } as BuiltInEdge | RoutedEdge;
  });

  function partDetails(node: GraphNode) {
    const annotation = annotations[node.id];
    const match = productOf(capabilities, node);
    const service =
      match?.serviceName ?? (match?.capabilityName ? readable(match.capabilityName) : undefined);
    const newService =
      productOf(capabilities, node, annotation?.newKind ?? "")?.serviceName ?? "a matching service";
    const matched =
      node.evidence.status === "inferred" &&
      !!annotation?.originalKind &&
      annotation.newKind === node.kind &&
      annotation.originalKind !== node.kind;
    const name = (id: string) => readableName(nodeById.get(id)?.name ?? id);
    const reading = annotation?.reading;
    const correct = (correction: Correction | null) => {
      setCorrecting(null);
      onCorrect?.(node.id, correction);
      detailsHeadingRef.current?.focus();
    };
    return (
      <>
        <p className="part-product">
          <PartIcon match={match} />
          <span>
            {service ?? "Unknown type"}
            {match ? ` · ${capabilityLabels[match.capability]}` : ""}
            {" · "}
            {readableProvider(node.provider)}
            {node.region
              ? `, ${node.region}`
              : node.evidence.status === "proposed"
                ? ""
                : ", location not recorded"}
          </span>
        </p>
        {!!node.marks?.length && (
          <>
            <PartMarks marks={node.marks} className="part-marks-details" />
            <ul className="part-mark-sources">
              {node.marks.map((mark) => (
                <li key={mark.name}>
                  {markWords[mark.name]}: {evidenceWords[mark.evidence.status]}{" "}
                  {mark.evidence.source}
                </li>
              ))}
            </ul>
          </>
        )}
        {node.evidence.status === "proposed" && (
          <p className="part-why" dir="auto">
            {node.evidence.source}
          </p>
        )}
        {onCorrect &&
          (correcting === node.id ? (
            <CorrectPart
              key={node.id}
              node={node}
              catalog={capabilities}
              onSave={correct}
              onCancel={() => {
                setCorrecting(null);
                detailsHeadingRef.current?.focus();
              }}
            />
          ) : (
            <button type="button" className="correct-action" onClick={() => setCorrecting(node.id)}>
              Correct this
            </button>
          ))}
        {annotation?.tag && (
          <p className="part-test">
            <strong>{tagInfo[annotation.tag].label}</strong>
            {annotation.reason ? `: ${annotation.reason}.` : ""}
          </p>
        )}
        {annotation?.tag &&
          annotation.notes?.map((note) => (
            <p key={note} className="answer-note">
              {note}
            </p>
          ))}
        {annotation?.verdict && (
          <div>
            <h4>
              {annotation.verdict === "added"
                ? "Why it was added"
                : annotation.verdict === "changed"
                  ? "What changed"
                  : "When it moves"}
            </h4>
            <p>
              {annotation.verdict === "changed"
                ? "The last change of the design changed this part. Open Design to see the change."
                : annotation.verdict === "unsupported"
                  ? "No matching service was found, so it stays as it is until you decide."
                  : annotation.verdict === "works with changes"
                    ? `It becomes ${newService}, which works with these differences:`
                    : annotation.verdict === "equivalent"
                      ? `It becomes ${newService} and works the same way.`
                      : annotation.verdict === "added"
                        ? node.evidence.source
                        : annotation.verdict === "goes along"
                          ? "It needs no decision of its own."
                          : "Nothing changes."}
            </p>
            {!!annotation.differences?.length && (
              <ul>
                {annotation.differences.map((difference) => (
                  <li key={difference}>{difference}</li>
                ))}
              </ul>
            )}
            {annotation.locationRequired && <p>Choose a location before you build.</p>}
          </div>
        )}
        <CorrectLinks
          key={`links ${node.id}`}
          node={node}
          graph={graphData}
          reading={links?.reading ?? []}
          corrections={links?.corrections ?? noLinkCorrections}
          name={name}
          onChange={onCorrectLink}
          drawn={drawn?.source === node.id ? drawn.target : null}
          onDrawnDone={() => setDrawn(null)}
        />
        <h4>Where this comes from</h4>
        <p>
          <strong>{evidenceWords[node.evidence.status]}</strong>
          {reading
            ? ""
            : matched
              ? " It was matched from the original part."
              : node.evidence.status === "proposed"
                ? ""
                : ` ${node.evidence.source}`}
        </p>
        {reading && (
          <div className="part-reading">
            <p>
              Read before as <strong>{readableName(reading.name)}</strong>,{" "}
              {productOf(capabilities, reading)?.serviceName ?? `type ${reading.kind}`}.{" "}
              {evidenceWords[reading.evidence.status]} {reading.evidence.source}
            </p>
            {onCorrect && (
              <button type="button" onClick={() => correct(null)}>
                Undo correction
              </button>
            )}
          </div>
        )}
        <details>
          <summary>Details</summary>
          <dl className="part-facts">
            <dt>Name</dt>
            <dd>{node.name}</dd>
            <dt>Type</dt>
            <dd>{node.kind}</dd>
            <dt>ID</dt>
            <dd>{node.id}</dd>
            {annotation?.originalKind && annotation.originalKind !== node.kind && (
              <>
                <dt>Type before the move</dt>
                <dd>{annotation.originalKind}</dd>
              </>
            )}
            <dt>Cloud</dt>
            <dd>{readableProvider(node.provider)}</dd>
            <dt>Region</dt>
            <dd>{node.region ?? "Not recorded"}</dd>
            {!!node.zones?.length && (
              <>
                <dt>Zones</dt>
                <dd>{node.zones.join(", ")}</dd>
              </>
            )}
            <dt>Source</dt>
            <dd>{node.evidence.source}</dd>
          </dl>
        </details>
      </>
    );
  }

  const standalone = panelMode === undefined;
  const showSearch = standalone || panelMode === "search";
  const showDetails = standalone || panelMode === "details";
  const showList = standalone || panelMode === "list";
  const graphTables = (
    <div className="graph-tables">
      <h3 id="graph-list-components">Components</h3>
      <ul className="graph-list" aria-labelledby="graph-list-components">
        {visibleGraphNodes.map((node) => {
          const annotation = annotations[node.id];
          const status = [
            annotation?.tag ? tagInfo[annotation.tag].label : "",
            verdictBadges[annotation?.verdict ?? ""]?.label ?? "",
            ...(node.marks ?? []).map((mark) => markWords[mark.name]),
          ].filter(Boolean);
          return (
            <li key={node.id}>
              <span className="graph-list-line">
                <button
                  type="button"
                  className="table-select"
                  aria-pressed={selectedId === node.id}
                  onClick={() => selectNode(node.id)}
                >
                  {readableName(node.name)}
                </button>{" "}
                <PartProduct node={node} catalog={capabilities} />
              </span>
              <small>
                {[
                  readableProvider(node.provider),
                  node.region ?? "Region not specified",
                  ...status,
                ].join(" · ")}
              </small>
            </li>
          );
        })}
      </ul>
      <h3 id="graph-list-connections">Connections</h3>
      <ul className="graph-list" aria-labelledby="graph-list-connections">
        {visibleConnections.map((connection) => (
          <li key={connection.id}>
            <span className="graph-list-line">
              {linkSentence(connection, (id) => readableName(nodeById.get(id)?.name ?? id))}
            </span>
            <small>
              {readable(connection.evidence.status)} — {connection.evidence.source}
            </small>
          </li>
        ))}
      </ul>
    </div>
  );

  if (!valid) {
    return (
      <section className="graph-view" aria-label="Your system">
        <p className="graph-message" role="alert">
          This design cannot be shown. Check that every part, its source and every connection match
          the design format.
        </p>
      </section>
    );
  }

  if (graphData.nodes.length === 0) {
    return (
      <section className="graph-view" aria-label="Your system">
        <p className="graph-message">
          This design has no parts yet. Add parts and connections to explore it.
        </p>
      </section>
    );
  }

  return (
    <section
      ref={viewRef}
      className={`graph-view${standalone ? "" : " graph-view-integrated"}`}
      aria-label="Explore your system"
    >
      {showSearch && standalone && (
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
      )}
      {panelMode === "search" && (
        <aside className="graph-integrated-panel graph-search-panel" aria-label="Search components">
          <div className="integrated-panel-heading">
            <h2>Search components</h2>
            <button
              type="button"
              className="panel-close"
              aria-label="Close search panel"
              onClick={closePanel}
            >
              <X size={20} aria-hidden="true" />
            </button>
          </div>
          <label htmlFor="graph-search">Search by name or kind</label>
          <input
            ref={searchRef}
            id="graph-search"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="For example, database"
          />
          <p className="graph-count" aria-live="polite">
            {visibleGraphNodes.length} of {graphData.nodes.length} components
          </p>
        </aside>
      )}

      {catalogState === "loading" && (
        <p className="catalog-status" role="status" data-loading="">
          Loading service categories…
        </p>
      )}
      {catalogState === "error" && (
        <p className="catalog-status" role="status">
          Service categories are unavailable. Unmatched components are shown as Other.
        </p>
      )}

      {visibleGraphNodes.length > 0 ? (
        <ReactFlowProvider key={vertical ? "narrow" : "wide"}>
          <GraphCanvas
            nodes={flowNodes}
            edges={flowEdges}
            areas={layout.areas}
            onSelect={selectNode}
            onPoint={setPointId}
            onFocusPart={setFocusId}
            vertical={vertical}
            focusPath={focusPath?.path}
            onDraw={
              onCorrectLink && !vertical && !onPick
                ? (source, target) => {
                    selectNode(source);
                    // The form for the drawn link takes the focus, not the heading of the panel.
                    focusPanel.current = false;
                    setDrawn({ source, target });
                  }
                : undefined
            }
          />
        </ReactFlowProvider>
      ) : (
        <p className="graph-message">No components match “{query}”. Try another name or kind.</p>
      )}

      {showDetails && selectedNode ? (
        <aside
          className={`node-details${standalone ? "" : " graph-integrated-panel"}`}
          aria-live="polite"
          aria-labelledby="selected-node-title"
        >
          <div className="details-heading">
            <h3 id="selected-node-title" ref={detailsHeadingRef} tabIndex={-1}>
              {readableName(selectedNode.name)}
            </h3>
            <button
              className="panel-close"
              type="button"
              onClick={closePanel}
              aria-label="Close part details"
            >
              <X size={20} aria-hidden="true" />
            </button>
          </div>
          {partDetails(selectedNode)}
        </aside>
      ) : showDetails && !selectedNode && standalone ? (
        <p className="selection-hint">Select a part to see what it is and what it needs.</p>
      ) : null}
      {showDetails && !selectedNode && !standalone && (
        <aside className="graph-integrated-panel details-empty-panel" aria-label="Part details">
          <div className="integrated-panel-heading">
            <h2>Part details</h2>
            <button
              type="button"
              className="panel-close"
              aria-label="Close part details"
              onClick={closePanel}
            >
              <X size={20} aria-hidden="true" />
            </button>
          </div>
          <p className="selection-hint">Select a part to see what it is and what it needs.</p>
        </aside>
      )}

      {showList && standalone && (
        <details className="graph-table-details">
          <summary>View the same system as a list</summary>
          {graphTables}
        </details>
      )}
      {panelMode === "list" && (
        <aside
          className="graph-integrated-panel graph-list-panel"
          aria-label="Components and connections"
        >
          <div className="integrated-panel-heading">
            <h2 ref={listHeadingRef} tabIndex={-1}>
              Components and connections
            </h2>
            <button
              type="button"
              className="panel-close"
              aria-label="Close list panel"
              onClick={closePanel}
            >
              <X size={20} aria-hidden="true" />
            </button>
          </div>
          {graphTables}
        </aside>
      )}
    </section>
  );
}
