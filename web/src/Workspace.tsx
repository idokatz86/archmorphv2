import {
  ChevronDown,
  Download,
  FlaskConical,
  GitCompare,
  Lightbulb,
  Redo2,
  Save,
  Search,
  TriangleAlert,
  Undo2,
  WandSparkles,
  X,
} from "lucide-react";
import { type CSSProperties, type ReactNode, useEffect, useRef, useState } from "react";
import { applyTheme, shownTheme, type Theme } from "./theme";

export type Panel =
  | "about"
  | "change"
  | "test"
  | "compare"
  | "export"
  | "warnings"
  | "details"
  | "list"
  | "search"
  | null;

export function Workspace({
  children,
  panel,
  onPanel,
  panelContent,
  hasVariant,
  hasNewer = false,
  version,
  onVersion,
  warningCount,
  hasDesign = false,
  brokenPromises = 0,
  onNew,
  onOtherText,
  onOpen,
  onSave,
  canUndo = false,
  canRedo = false,
  onUndo,
  onRedo,
}: {
  children: ReactNode;
  panel: Panel;
  onPanel: (panel: Panel) => void;
  panelContent: ReactNode;
  hasVariant: boolean;
  /** Newer Terraform files were read and can be shown instead of the design. */
  hasNewer?: boolean;
  version: "original" | "variant" | "newer";
  onVersion: (version: "original" | "variant" | "newer") => void;
  warningCount: number;
  /** The app designed this system, so it can say why and change it. */
  hasDesign?: boolean;
  /** How many promises the design that is shown breaks. */
  brokenPromises?: number;
  onNew: () => void;
  onOtherText: () => void;
  onOpen: () => void;
  onSave: () => void;
  canUndo?: boolean;
  canRedo?: boolean;
  onUndo?: () => void;
  onRedo?: () => void;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [theme, setTheme] = useState<Theme>(shownTheme);
  const [sheetLowered, setSheetLowered] = useState(false);
  const [sheetDrag, setSheetDrag] = useState(0);
  const [sheetHeight, setSheetHeight] = useState<number | null>(null);
  const shellRef = useRef<HTMLElement>(null);
  const dragStart = useRef<number | null>(null);
  const dragged = useRef(false);
  const trigger = useRef<HTMLElement | null>(null);
  const menuTrigger = useRef<HTMLButtonElement>(null);
  const previousPanel = useRef<Panel>(null);
  const openerCaptured = useRef(false);
  const panelRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (panel && previousPanel.current !== panel) {
      const active = document.activeElement;
      // A part opened from inside an open tool keeps the tool's button as the place to return to.
      const fromOpenTool =
        previousPanel.current !== null &&
        (!(active instanceof HTMLElement) ||
          active === document.body ||
          !!panelRef.current?.contains(active) ||
          !!active.closest(".graph-integrated-panel"));
      if (
        !openerCaptured.current &&
        !fromOpenTool &&
        active instanceof HTMLElement &&
        active !== document.body
      ) {
        trigger.current = active;
      }
      openerCaptured.current = false;
      if (!["details", "list", "search"].includes(panel)) panelRef.current?.focus();
    } else if (previousPanel.current && !panel) {
      // A part that was opened from the canvas has already taken the focus back.
      if (!document.activeElement?.closest(".react-flow__node")) trigger.current?.focus();
      trigger.current = null;
    }
    previousPanel.current = panel;
    setSheetLowered(false);
  }, [panel]);

  // On a phone the canvas ends where the open panel begins, whatever its height.
  useEffect(() => {
    const shell = shellRef.current;
    if (!shell || !panel) {
      setSheetHeight(null);
      return;
    }
    let observed: Element | null = null;
    const sizes = new ResizeObserver(measure);
    const changes = new MutationObserver(measure);
    function measure() {
      const sheet = shell?.querySelector(".workspace-panel:not([hidden]), .graph-integrated-panel");
      if (sheet !== observed) {
        if (observed) sizes.unobserve(observed);
        if (sheet) sizes.observe(sheet);
        observed = sheet ?? null;
      }
      setSheetHeight(sheet instanceof HTMLElement ? sheet.offsetHeight : null);
    }
    measure();
    changes.observe(shell, { childList: true, subtree: true });
    return () => {
      sizes.disconnect();
      changes.disconnect();
    };
  }, [panel]);

  // A sheet lowered on a phone is raised again when the window becomes wide.
  useEffect(() => {
    const media = window.matchMedia?.("(max-width: 700px)");
    if (!media) return;
    const update = () => {
      if (!media.matches) setSheetLowered(false);
    };
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  function toggleTheme() {
    const next = theme === "dark" ? "light" : "dark";
    applyTheme(next);
    setTheme(next);
  }

  function endSheetDrag() {
    if (dragStart.current === null) return;
    dragStart.current = null;
    if (sheetDrag > 48) setSheetLowered(true);
    else if (sheetDrag < -48) setSheetLowered(false);
    setSheetDrag(0);
  }

  function show(next: Panel) {
    if (next) {
      trigger.current = menuOpen ? menuTrigger.current : (document.activeElement as HTMLElement);
      openerCaptured.current = true;
    }
    onPanel(next);
    setMenuOpen(false);
  }

  function close() {
    onPanel(null);
    setMenuOpen(false);
    (menuOpen ? menuTrigger.current : trigger.current)?.focus();
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && (panel || menuOpen)) {
        event.preventDefault();
        close();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  return (
    <main
      ref={shellRef}
      className={`workspace-shell${panel ? " has-panel" : ""}${hasVariant || hasNewer ? " has-versions" : ""}${sheetLowered ? " sheet-lowered" : ""}`}
      style={
        sheetHeight === null
          ? undefined
          : ({
              "--sheet-height": `${Math.max(0, sheetHeight - Math.max(0, sheetDrag))}px`,
            } as CSSProperties)
      }
    >
      <div className="workspace-graph">{children}</div>
      <div className="workspace-menu">
        <button
          ref={menuTrigger}
          className="menu-trigger"
          type="button"
          aria-label="Archmorph menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen(!menuOpen)}
        >
          <span className="brand-mark" aria-hidden="true" />
          <strong>Archmorph</strong>
          <ChevronDown size={18} aria-hidden="true" />
        </button>
        {menuOpen && (
          <div className="menu-popover">
            <button type="button" onClick={onNew}>
              New
            </button>
            <button
              type="button"
              onClick={() => {
                setMenuOpen(false);
                onOpen();
              }}
            >
              Open
            </button>
            <button
              type="button"
              onClick={() => {
                setMenuOpen(false);
                onSave();
              }}
            >
              Save
            </button>
            <button type="button" onClick={onOtherText}>
              Start from other text
            </button>
            <button type="button" onClick={() => show("search")}>
              Search
            </button>
            <button type="button" onClick={() => show("list")}>
              View as a list
            </button>
            <button
              className="theme-switch"
              type="button"
              role="switch"
              aria-checked={theme === "dark"}
              onClick={toggleTheme}
            >
              Dark mode
              <span className="switch-track" aria-hidden="true">
                <span className="switch-thumb" />
              </span>
            </button>
          </div>
        )}
      </div>
      {(hasVariant || hasNewer) && (
        <fieldset className="workspace-versions" aria-label="System version">
          <button
            type="button"
            aria-pressed={version === "original"}
            onClick={() => onVersion("original")}
          >
            Original
          </button>
          {hasVariant && (
            <button
              type="button"
              aria-pressed={version === "variant"}
              onClick={() => onVersion("variant")}
            >
              New version
            </button>
          )}
          {hasNewer && (
            <button
              type="button"
              aria-pressed={version === "newer"}
              onClick={() => onVersion("newer")}
            >
              Newer files
            </button>
          )}
        </fieldset>
      )}
      <div className="workspace-actions">
        {warningCount > 0 && (
          <button
            className="warnings-action"
            type="button"
            aria-label={`${warningCount} ${warningCount === 1 ? "thing" : "things"} to check`}
            onClick={() => show("warnings")}
          >
            <TriangleAlert size={18} aria-hidden="true" />
            {warningCount}
            <span> {warningCount === 1 ? "thing" : "things"} to check</span>
          </button>
        )}
        {(canUndo || canRedo) && (
          <>
            <button
              className="history-action"
              type="button"
              aria-label="Undo"
              aria-disabled={!canUndo}
              title="Undo (Ctrl+Z)"
              onClick={() => canUndo && onUndo?.()}
            >
              <Undo2 size={18} aria-hidden="true" />
              <span>Undo</span>
            </button>
            <button
              className="history-action"
              type="button"
              aria-label="Redo"
              aria-disabled={!canRedo}
              title="Redo (Ctrl+Shift+Z)"
              onClick={() => canRedo && onRedo?.()}
            >
              <Redo2 size={18} aria-hidden="true" />
              <span>Redo</span>
            </button>
          </>
        )}
        <button className="save-action" type="button" onClick={onSave}>
          <Save size={18} aria-hidden="true" /> Save
        </button>
        <button className="primary" type="button" onClick={() => show("export")}>
          <Download size={18} aria-hidden="true" /> <span className="export-label">Export</span>
        </button>
      </div>
      <nav className={`workspace-dock${hasDesign ? " has-about" : ""}`} aria-label="System tools">
        {hasDesign && (
          <button type="button" aria-pressed={panel === "about"} onClick={() => show("about")}>
            <Lightbulb size={19} aria-hidden="true" /> Design
          </button>
        )}
        <button type="button" aria-pressed={panel === "change"} onClick={() => show("change")}>
          <WandSparkles size={19} aria-hidden="true" /> Change
        </button>
        <button type="button" aria-pressed={panel === "test"} onClick={() => show("test")}>
          <FlaskConical size={19} aria-hidden="true" /> Test
          {brokenPromises > 0 && (
            <span className="dock-broken">
              <span aria-hidden="true">{brokenPromises}</span>
              <span className="visually-hidden">
                , {brokenPromises} broken {brokenPromises === 1 ? "promise" : "promises"}
              </span>
            </span>
          )}
        </button>
        <button type="button" aria-pressed={panel === "compare"} onClick={() => show("compare")}>
          <GitCompare size={19} aria-hidden="true" /> Compare
        </button>
        <button
          className="dock-search"
          type="button"
          aria-label="Search"
          aria-pressed={panel === "search"}
          onClick={() => show("search")}
        >
          <Search size={19} aria-hidden="true" />
        </button>
      </nav>
      <aside
        ref={panelRef}
        tabIndex={-1}
        className={`workspace-panel${sheetLowered ? " sheet-lowered" : ""}`}
        style={sheetDrag ? { transform: `translateY(${Math.max(0, sheetDrag)}px)` } : undefined}
        aria-label={`${panel} panel`}
        hidden={!panel || panel === "details" || panel === "list" || panel === "search"}
      >
        <button className="panel-close" type="button" aria-label="Close panel" onClick={close}>
          <X size={20} aria-hidden="true" />
        </button>
        <button
          className="sheet-handle"
          type="button"
          aria-expanded={!sheetLowered}
          aria-label={sheetLowered ? "Raise the panel" : "Lower the panel"}
          onPointerDown={(event) => {
            dragStart.current = event.clientY;
            dragged.current = false;
            event.currentTarget.setPointerCapture?.(event.pointerId);
          }}
          onPointerMove={(event) => {
            if (dragStart.current === null) return;
            const distance = event.clientY - dragStart.current;
            if (Math.abs(distance) > 6) dragged.current = true;
            setSheetDrag(distance);
          }}
          onPointerUp={endSheetDrag}
          onPointerCancel={endSheetDrag}
          onClick={() => {
            if (!dragged.current) setSheetLowered(!sheetLowered);
            dragged.current = false;
          }}
        >
          <span aria-hidden="true" />
        </button>
        <div className="panel-body" inert={sheetLowered}>
          {panelContent}
        </div>
      </aside>
    </main>
  );
}
