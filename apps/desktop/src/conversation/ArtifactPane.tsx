import { Check, Code2, Copy, ExternalLink, FolderOpen, Maximize2, Minimize2, RefreshCw, X } from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { closePane, type Pane } from "../artifacts";
import { usePaneWidth } from "../paneWidth";
import { useStore, type Store } from "../store";
import { fileKind } from "./FileChip";

const WIDTH = 560;
const LEAST = 380;

/**
 * What V.O.I.D. made, drawn as it looks: pages run in a sandbox, documents, sheets, slides and PDFs show their real
 * layout. When the window is too small for one more pane it grows, to the left first, and shrinks back afterwards.
 */
export function ArtifactPane({
  store,
  beside,
  onOpenCode,
}: {
  store: Store<Pane>;
  /** How wide everything next to this pane needs to be, in pixels. */
  beside: number;
  onOpenCode?: ((path: string) => void) | undefined;
}) {
  const pane = useStore(store);
  const size = usePaneWidth("void.artifact-width.v1", WIDTH, LEAST, 1100, "left");
  const [full, setFull] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [loading, setLoading] = useState(true);
  const [again, setAgain] = useState(0);
  const wanted = useRef(beside + size.width);

  useEffect(() => {
    void window.void.fitWindow(wanted.current);
    return () => void window.void.fitWindow(0);
  }, []);
  const path = pane.active;
  useEffect(() => {
    setLoading(true);
    setNote(null);
  }, [path, pane.rev, again]);

  if (!path) return null;
  const { name, kind, code } = fileKind(path);
  // The same report in several formats is told apart by its format, not by a name that is cut off.
  const stem = (f: string) => fileKind(f).name.replace(/\.\w+$/, "");
  const called = (f: string) => (pane.files.some((g) => g !== f && stem(g) === stem(f)) ? fileKind(f).kind : fileKind(f).name);
  const act = (what: Promise<{ ok: true } | { ok: false; error: string }>) => {
    setNote(null);
    void what.then((r) => setNote(r.ok ? null : r.error));
  };
  const copy = async () => {
    const r = await window.void.previewFile(path);
    if (!r.ok) return setNote(r.error);
    await window.void.copyText(r.value.text ?? r.value.location);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <aside className={full ? "artifact-pane full" : "artifact-pane"} aria-label="Artifact" style={{ "--artifact-w": `${size.width}px` } as CSSProperties}>
      <div className="pane-resizer left" role="separator" aria-orientation="vertical" aria-label="Resize the artifact pane" onPointerDown={size.onResizeStart} />
      <header className="artifact-bar">
        <div className="artifact-name">
          <strong title={path}>{name}</strong>
          <span>{kind}</span>
        </div>
        <div className="artifact-acts">
          {code && onOpenCode && (
            <button type="button" className="icon-btn" title="Open in Code" aria-label="Open in Code" onClick={() => onOpenCode(path)}>
              <Code2 size={16} aria-hidden />
            </button>
          )}
          <button type="button" className="icon-btn" title={code ? "Copy the source" : "Copy the text"} aria-label="Copy" onClick={() => void copy()}>
            {copied ? <Check size={16} aria-hidden /> : <Copy size={16} aria-hidden />}
          </button>
          <button type="button" className="icon-btn" title="Draw it again" aria-label="Reload" onClick={() => setAgain((n) => n + 1)}>
            <RefreshCw size={15} aria-hidden />
          </button>
          <button type="button" className="icon-btn" title="Show in folder" aria-label="Show in folder" onClick={() => act(window.void.revealFile(path))}>
            <FolderOpen size={16} aria-hidden />
          </button>
          <button type="button" className="icon-btn" title="Open in its own app" aria-label="Open in its own app" onClick={() => act(window.void.openFile(path))}>
            <ExternalLink size={16} aria-hidden />
          </button>
          <button type="button" className="icon-btn" title={full ? "Smaller" : "Fill the window"} aria-label={full ? "Smaller" : "Fill the window"} onClick={() => setFull((f) => !f)}>
            {full ? <Minimize2 size={15} aria-hidden /> : <Maximize2 size={15} aria-hidden />}
          </button>
          <button type="button" className="icon-btn" title="Close" aria-label="Close the artifact" onClick={() => closePane(store)}>
            <X size={17} aria-hidden />
          </button>
        </div>
      </header>
      {pane.files.length > 1 && (
        <div className="artifact-tabs" role="tablist" aria-label="Files">
          {pane.files.map((f) => {
            const { Icon, name: whole } = fileKind(f);
            return (
              <button key={f} type="button" role="tab" aria-selected={f === path} className={f === path ? "on" : ""} title={whole} onClick={() => store.set((p) => ({ ...p, active: f }))}>
                <Icon size={13} aria-hidden />
                <span>{called(f)}</span>
              </button>
            );
          })}
        </div>
      )}
      {note && (
        <p className="artifact-note" role="alert">
          {note}
        </p>
      )}
      <div className="artifact-stage" data-testid="artifact-stage">
        {loading && <p className="artifact-loading">Opening\u2026</p>}
        <iframe
          key={`${path}:${pane.rev}:${again}`}
          title={name}
          sandbox="allow-scripts allow-popups"
          src={`void-artifact://render/?path=${encodeURIComponent(path)}`}
          onLoad={() => setLoading(false)}
        />
      </div>
    </aside>
  );
}
