import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import type { FileTreeEntry } from "../../electron/bridge";
import { grantPermission, useChatPermissions } from "../conversation/ChatPermissions";
import { usePaneWidth } from "../paneWidth";

type Tab = { id: string; path: string; kind: "file" | "preview" };
type Dialog = { kind: "file" | "folder" | "line" | "find"; value: string } | null;

function fileName(path: string): string {
  return path.split(/[/\\]/).pop() || path;
}

function isHtml(path: string): boolean {
  return /\.html?$/i.test(path);
}

export function Ide({
  openPath,
  openPaths,
  menuCommand,
  onMenuHandled,
  switcher,
}: {
  openPath: string | null;
  openPaths?: readonly string[];
  menuCommand?: string | null;
  onMenuHandled?: () => void;
  switcher: ReactNode;
}) {
  const perms = useChatPermissions();
  const editor = useRef<HTMLTextAreaElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const [entries, setEntries] = useState<FileTreeEntry[]>([]);
  const [tabs, setTabs] = useState<Tab[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [buffers, setBuffers] = useState<Record<string, { text: string; saved: string }>>({});
  const [notice, setNotice] = useState<string | null>(null);
  const [explorer, setExplorer] = useState(true);
  const explorerPane = usePaneWidth("void.explorer-width.v1", 280, 200, 460);
  const [terminal, setTerminal] = useState(false);
  const [wrap, setWrap] = useState(true);
  const [query, setQuery] = useState("");
  const [output, setOutput] = useState("VOID terminal — Run a .py file, or open an HTML preview.\n");
  const [dialog, setDialog] = useState<Dialog>(null);
  const [cursor, setCursor] = useState({ line: 1, col: 1 });
  const [previewNonce, setPreviewNonce] = useState(0);

  const active = tabs.find((t) => t.id === activeId) ?? null;
  const buffer = active?.kind === "file" ? buffers[active.path] : undefined;
  const text = buffer?.text ?? "";
  const dirty = Boolean(buffer && buffer.text !== buffer.saved);

  const reload = useCallback(() => {
    void window.void.listWorkspace().then((r) => {
      if (r.ok) setEntries(r.value.entries);
      else setNotice(r.error);
    });
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  const loadFile = useCallback((path: string) => {
    void window.void.previewFile(path).then((r) => {
      if (!r.ok) {
        setNotice(r.error);
        return;
      }
      const next = r.value.text ?? "";
      setBuffers((cur) => (cur[path] ? cur : { ...cur, [path]: { text: next, saved: next } }));
    });
  }, []);

  const openFile = useCallback(
    (path: string, preview = false) => {
      const fileTab: Tab = { id: `file:${path}`, path, kind: "file" };
      setTabs((cur) => (cur.some((t) => t.id === fileTab.id) ? cur : [...cur, fileTab]));
      loadFile(path);
      if (preview && isHtml(path)) {
        const previewTab: Tab = { id: `preview:${path}`, path, kind: "preview" };
        setTabs((cur) => (cur.some((t) => t.id === previewTab.id) ? cur : [...cur, previewTab]));
        setActiveId(previewTab.id);
      } else {
        setActiveId(fileTab.id);
      }
    },
    [loadFile],
  );

  useEffect(() => {
    const paths = openPaths?.length ? openPaths : openPath ? [openPath] : [];
    for (const path of paths) openFile(path, isHtml(path));
  }, [openPath, openPaths, openFile]);

  const closeTab = (id: string) => {
    setTabs((cur) => {
      const next = cur.filter((t) => t.id !== id);
      if (activeId === id) setActiveId(next.at(-1)?.id ?? null);
      return next;
    });
  };

  const save = () => {
    if (!active || active.kind !== "file") return;
    if (!perms.allowFileAccess) {
      setNotice("Allow file access to save in the workspace.");
      return;
    }
    const body = buffers[active.path]?.text ?? "";
    void window.void.writeFile(active.path, body).then((r) => {
      if (!r.ok) setNotice(r.error);
      else {
        setBuffers((cur) => ({ ...cur, [active.path]: { text: body, saved: body } }));
        setNotice(null);
        setPreviewNonce((n) => n + 1);
        reload();
      }
    });
  };

  const runActive = () => {
    if (!active) return;
    if (isHtml(active.path)) {
      openFile(active.path, true);
      setOutput((cur) => `${cur}Preview ${fileName(active.path)}\n`);
      setTerminal(true);
      return;
    }
    if (!/\.py$/i.test(active.path)) {
      setNotice("Run works for .py scripts and HTML previews.");
      return;
    }
    if (!perms.allowFileAccess) {
      setNotice("Allow file access to run a workspace script.");
      return;
    }
    setTerminal(true);
    setOutput((cur) => `${cur}> python ${active.path}\n`);
    void window.void.runFile(active.path).then((r) => {
      if (!r.ok) {
        setOutput((cur) => `${cur}${r.error}\n`);
        return;
      }
      const chunk = [r.value.stdout, r.value.stderr, `exit ${r.value.code}`].filter(Boolean).join("\n");
      setOutput((cur) => `${cur}${chunk}\n`);
    });
  };

  const applyDialog = () => {
    if (!dialog) return;
    const value = dialog.value.trim();
    if (dialog.kind === "file" && value) {
      if (!perms.allowFileAccess) {
        setNotice("Allow file access to create a file.");
      } else {
        void window.void.writeFile(value.replace(/\\/g, "/"), "").then((r) => {
          if (!r.ok) setNotice(r.error);
          else {
            reload();
            openFile(r.value.path);
          }
        });
      }
    }
    if (dialog.kind === "folder" && value) {
      if (!perms.allowFileAccess) {
        setNotice("Allow file access to create a folder.");
      } else {
        void window.void.makeFolder(value.replace(/\\/g, "/")).then((r) => {
          if (!r.ok) setNotice(r.error);
          else reload();
        });
      }
    }
    if (dialog.kind === "line" && editor.current && active?.kind === "file") {
      const line = Math.max(1, Number(value) || 1);
      const rows = text.split("\n");
      const index = rows.slice(0, line - 1).reduce((n, row) => n + row.length + 1, 0);
      editor.current.focus();
      editor.current.setSelectionRange(index, index);
    }
    if (dialog.kind === "find") setQuery(value);
    setDialog(null);
  };

  const findNext = () => {
    if (!editor.current || !query) return;
    const from = editor.current.selectionEnd;
    const at = text.toLowerCase().indexOf(query.toLowerCase(), from);
    const hit = at >= 0 ? at : text.toLowerCase().indexOf(query.toLowerCase());
    if (hit < 0) return;
    editor.current.focus();
    editor.current.setSelectionRange(hit, hit + query.length);
  };

  const command = (item: string) => {
    const area = editor.current;
    if (item === "new-file") setDialog({ kind: "file", value: "notes/untitled.html" });
    if (item === "new-folder") setDialog({ kind: "folder", value: "projects/name" });
    if (item === "save") save();
    if (item === "close" && activeId) closeTab(activeId);
    if (item === "close-all") {
      setTabs([]);
      setActiveId(null);
    }
    if (item === "refresh") reload();
    if (item === "undo") document.execCommand("undo");
    if (item === "redo") document.execCommand("redo");
    if (item === "cut") document.execCommand("cut");
    if (item === "copy") document.execCommand("copy");
    if (item === "paste") {
      void navigator.clipboard.readText().then((clip) => {
        if (!area || !active || active.kind !== "file") return;
        const start = area.selectionStart;
        const end = area.selectionEnd;
        const next = `${area.value.slice(0, start)}${clip}${area.value.slice(end)}`;
        setBuffers((cur) => ({
          ...cur,
          [active.path]: { text: next, saved: cur[active.path]?.saved ?? "" },
        }));
      });
    }
    if (item === "find") setDialog({ kind: "find", value: query });
    if (item === "select-all" && area) {
      area.focus();
      area.setSelectionRange(0, area.value.length);
    }
    if (item === "explorer") setExplorer((v) => !v);
    if (item === "preview" && active) openFile(active.path, true);
    if (item === "terminal") setTerminal((v) => !v);
    if (item === "wrap") setWrap((v) => !v);
    if (item === "goto-file") {
      setExplorer(true);
      setQuery("");
      window.setTimeout(() => search.current?.focus(), 0);
    }
    if (item === "goto-line") setDialog({ kind: "line", value: String(cursor.line) });
    if (item === "run") runActive();
    if (item === "clear-term") setOutput("");
    if (item === "new-term") {
      setTerminal(true);
      setOutput("VOID terminal\n");
    }
  };
  const commandRef = useRef(command);
  commandRef.current = command;
  useEffect(() => {
    if (!menuCommand) return;
    commandRef.current(menuCommand);
    onMenuHandled?.();
  }, [menuCommand, onMenuHandled]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "F5") {
        e.preventDefault();
        runActive();
        return;
      }
      if (!(e.ctrlKey || e.metaKey)) return;
      const key = e.key.toLowerCase();
      if (key === "s") {
        e.preventDefault();
        save();
      }
      if (key === "w" && activeId) {
        e.preventDefault();
        closeTab(activeId);
      }
      if (key === "f") {
        e.preventDefault();
        setDialog({ kind: "find", value: query });
      }
      if (key === "p") {
        e.preventDefault();
        setQuery("");
        setExplorer(true);
      }
      if (key === "`") {
        e.preventDefault();
        setTerminal((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });


  const files = useMemo(() => {
    const q = query.trim().toLowerCase();
    return entries.filter((e) => e.kind === "file" && (!q || e.path.toLowerCase().includes(q)));
  }, [entries, query]);
  const dirs = useMemo(() => entries.filter((e) => e.kind === "dir"), [entries]);

  return (
    <section className="ide" aria-label="Code">
      {switcher}
      <div
        className={`ide-body${explorer ? "" : " no-explorer"}`}
        style={explorer ? ({ "--explorer-w": `${explorerPane.width}px` } as CSSProperties) : undefined}
      >
        {explorer && (
          <aside className="ide-tree" aria-label="Explorer">
            <header className="ide-head">
              <h2>Explorer</h2>
              <button type="button" className="ghost small" onClick={reload}>
                Refresh
              </button>
            </header>
            {!perms.allowFileAccess && (
              <button type="button" className="ghost small ide-grant" onClick={() => grantPermission("allowFileAccess")}>
                Allow file access
              </button>
            )}
            <div className="ide-new">
              <input
                ref={search}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Go to file"
                aria-label="Go to file"
              />
            </div>
            <ul>
              {dirs.map((d) => (
                <li key={d.path} className="ide-dir">
                  {d.path}
                </li>
              ))}
              {files.map((f) => (
                <li key={f.path}>
                  <button
                    type="button"
                    className={active?.path === f.path ? "on" : ""}
                    onClick={() => openFile(f.path, false)}
                  >
                    {f.path}
                  </button>
                </li>
              ))}
            </ul>
            <div
              className="pane-resizer"
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize code explorer"
              onPointerDown={explorerPane.onResizeStart}
            />
          </aside>
        )}
        <div className="ide-editor">
          <div className="ide-tabs" role="group" aria-label="Open files">
            {tabs.map((tab) => (
              <div key={tab.id} className={`ide-tab${tab.id === activeId ? " on" : ""}`}>
                <button type="button" onClick={() => setActiveId(tab.id)}>
                  {tab.kind === "preview" ? `Preview · ${fileName(tab.path)}` : fileName(tab.path)}
                  {tab.kind === "file" && tab.path === active?.path && dirty ? " •" : ""}
                </button>
                <button type="button" className="ide-tab-close" aria-label={`Close ${fileName(tab.path)}`} onClick={() => closeTab(tab.id)}>
                  ×
                </button>
              </div>
            ))}
          </div>
          {notice && (
            <p className="notice" role="alert">
              {notice}
            </p>
          )}
          {dialog && (
            <form
              className="ide-dialog"
              onSubmit={(e) => {
                e.preventDefault();
                applyDialog();
              }}
            >
              <input
                autoFocus
                value={dialog.value}
                onChange={(e) => setDialog({ ...dialog, value: e.target.value })}
                aria-label={dialog.kind}
              />
              <button type="submit" className="ghost small">
                OK
              </button>
              <button type="button" className="ghost small" onClick={() => setDialog(null)}>
                Cancel
              </button>
            </form>
          )}
          {active?.kind === "preview" ? (
            <iframe
              title={`Preview ${fileName(active.path)}`}
              sandbox="allow-scripts"
              src={`void-artifact://preview/?path=${encodeURIComponent(active.path)}&v=${previewNonce}`}
            />
          ) : active?.kind === "file" ? (
            <textarea
              ref={editor}
              value={text}
              wrap={wrap ? "soft" : "off"}
              spellCheck={false}
              onChange={(e) => {
                const next = e.target.value;
                setBuffers((cur) => ({
                  ...cur,
                  [active.path]: { text: next, saved: cur[active.path]?.saved ?? "" },
                }));
              }}
              onSelect={(e) => {
                const el = e.currentTarget;
                const before = el.value.slice(0, el.selectionStart);
                const lines = before.split("\n");
                setCursor({ line: lines.length, col: (lines.at(-1)?.length ?? 0) + 1 });
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && dialog?.kind === "find") findNext();
              }}
            />
          ) : (
            <p className="muted ide-empty">Open a file from Explorer, or use Open in Code on an artifact.</p>
          )}
          {terminal && (
            <pre className="ide-terminal" aria-label="Terminal">
              {output}
            </pre>
          )}
          <footer className="ide-status">
            <span>{active ? active.path : "No file"}</span>
            <span>
              Ln {cursor.line}, Col {cursor.col}
            </span>
            <span>{dirty ? "Unsaved" : "Saved"}</span>
          </footer>
        </div>
      </div>
    </section>
  );
}
