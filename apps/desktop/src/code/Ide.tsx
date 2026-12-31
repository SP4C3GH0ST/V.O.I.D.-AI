import { Eye, Files, PanelBottom, PanelLeft, PanelRight, Pencil, Play, Search, Sparkles, X } from "lucide-react";
import { useEffect, useMemo, useState, type CSSProperties, type MouseEvent, type ReactNode } from "react";
import { openMenuAt } from "../menu/ContextMenu";
import { Picker } from "../menu/Picker";
import { usePaneWidth } from "../paneWidth";
import { useStore } from "../store";
import { ChangeBar } from "./ChangeBar";
import "./code.css";
import { Explorer, FolderButton } from "./Explorer";
import { canPreview, languageOf, runCommand, viewOnly } from "./languages";
import { Mark } from "./Mark";
import { SearchPane } from "./SearchPane";
import { activeTab, beside, code, cursor, fileName, parent, type CodeState, type Tab } from "./state";
import { TerminalPane } from "./TerminalPane";
import { DiffView, EditorHost, Preview } from "./Views";
import { NewProject, Welcome } from "./Welcome";
import * as bench from "./workbench";

const BESIDES = { chat: "none", persona: "none", none: "chat" } as const;

function Tabs({ s }: { s: CodeState }) {
  const menu = (e: MouseEvent, t: Tab) =>
    openMenuAt(
      e,
      [
        { label: "Close", keys: "Ctrl+W", run: () => void bench.closeTab(t.id) },
        { label: "Close the others", off: s.tabs.length < 2, run: () => void bench.closeOthers(t.id) },
        { label: "Close all", run: () => void bench.closeAll() },
        null,
        ...(t.kind === "file" && canPreview(t.path) ? [{ label: "Open preview", run: () => void bench.openFile(t.path, { kind: "view" }) }] : []),
        ...(t.kind === "view" && !viewOnly(t.path) ? [{ label: "Edit the source", run: () => void bench.openFile(t.path) }] : []),
        { label: "Show in Windows Explorer", run: () => void bench.revealInWindows(t.path) },
      ],
      fileName(t.path),
    );
  return (
    <div className="ide-tabs" role="tablist" aria-label="Open files">
      {s.tabs.map((t) => {
        const name = fileName(t.path);
        // Two files with one name are told apart by their folder.
        const twin = s.tabs.some((o) => o.path !== t.path && fileName(o.path) === name);
        const dirty = t.kind === "file" && s.dirty.includes(t.path);
        return (
          <div
            key={t.id}
            className={`ide-tab is-${t.kind}${t.id === s.active ? " on" : ""}${dirty ? " dirty" : ""}`}
            onAuxClick={(e) => e.button === 1 && void bench.closeTab(t.id)}
            onContextMenu={(e) => menu(e, t)}
          >
            <button type="button" role="tab" aria-selected={t.id === s.active} title={t.path} onClick={() => bench.activate(t.id)}>
              {t.kind === "view" ? <Eye size={13} aria-hidden /> : t.kind === "diff" ? <Sparkles size={13} aria-hidden /> : <Mark path={t.path} />}
              <span>{name}</span>
              {twin && <em>{fileName(parent(t.path)) || "."}</em>}
            </button>
            <button type="button" className="tab-close" aria-label={dirty ? `Save and close ${name}` : `Close ${name}`} onClick={() => void bench.closeTab(t.id)}>
              <X size={13} aria-hidden />
            </button>
          </div>
        );
      })}
    </div>
  );
}

function Hints() {
  return (
    <div className="ide-hints">
      <dl>
        {[
          ["Go to a file", "Ctrl P"],
          ["Find in all files", "Ctrl Shift F"],
          ["Change with V.O.I.D.", "Ctrl K"],
          ["Terminal", "Ctrl `"],
          ["All commands", "Ctrl Shift P"],
        ].map(([what, keys]) => (
          <div key={what}>
            <dt>{what}</dt>
            <dd>
              <kbd>{keys}</kbd>
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function Editing({ s }: { s: CodeState }) {
  const tab = activeTab(s);
  const proposal = tab?.kind === "diff" ? s.proposals[tab.path] : undefined;
  const shut = tab?.kind === "file" ? s.shut[tab.path] : undefined;
  const text = tab?.kind === "file" && !shut;
  return (
    <div className="ide-editor">
      {s.tabs.length > 0 && (
        <div className="ide-tabrow">
          <Tabs s={s} />
          <div className="ide-tabacts">
            {text && canPreview(tab.path) && (
              <button type="button" className="icon-btn" title="Open preview (Ctrl+Shift+V)" aria-label="Open preview" onClick={() => void bench.openFile(tab.path, { kind: "view" })}>
                <Eye size={15} aria-hidden />
              </button>
            )}
            {tab?.kind === "view" && !viewOnly(tab.path) && (
              <button type="button" className="icon-btn" title="Edit the source" aria-label="Edit the source" onClick={() => void bench.openFile(tab.path)}>
                <Pencil size={14} aria-hidden />
              </button>
            )}
            {text && !s.folder?.readOnly && (
              <button type="button" className="icon-btn" title="Change with V.O.I.D. (Ctrl+K)" aria-label="Change with V.O.I.D." onClick={() => bench.set({ asking: "change" })}>
                <Sparkles size={15} aria-hidden />
              </button>
            )}
            {text && runCommand(tab.path) && (
              <button type="button" className="icon-btn" title="Run (F5)" aria-label="Run" onClick={() => void bench.run()}>
                <Play size={15} aria-hidden />
              </button>
            )}
          </div>
        </div>
      )}
      {s.asking === "change" && text && <ChangeBar />}
      <div className="ide-stage" hidden={!text}>
        <EditorHost />
      </div>
      {proposal && tab && <DiffView key={tab.path} path={tab.path} proposal={proposal} />}
      {tab?.kind === "view" && <Preview key={tab.path} path={tab.path} />}
      {shut && tab && (
        <div className="view-out">
          <p>{shut}</p>
          <button type="button" className="ghost" onClick={() => void bench.revealInWindows(tab.path)}>
            Show in Windows Explorer
          </button>
        </div>
      )}
      {!tab && <Hints />}
    </div>
  );
}

function StatusLine({ s }: { s: CodeState }) {
  const at = useStore(cursor);
  const tab = activeTab(s);
  const text = tab?.kind === "file" && !s.shut[tab.path];
  return (
    <footer className="ide-status">
      {s.note ? (
        <button type="button" className={s.note.bad ? "ide-note bad" : "ide-note"} title="Dismiss" onClick={bench.clearNote} role={s.note.bad ? "alert" : "status"}>
          {s.note.text} <X size={11} aria-hidden />
        </button>
      ) : (
        <span className="ide-where">{s.folder ? (tab ? tab.path : s.folder.path) : ""}</span>
      )}
      {s.folder?.readOnly && <span>Read-only</span>}
      {s.busy && <span className="live">V.O.I.D. is writing…</span>}
      {text && (
        <span className="ide-facts">
          {at.selected > 0 && <span>{at.selected} selected</span>}
          <button type="button" title="Go to a line (Ctrl+G)" onClick={() => bench.set({ asking: "line" })}>
            Line {at.line}, column {at.column}
          </button>
          <span>{languageOf(tab.path).label}</span>
        </span>
      )}
    </footer>
  );
}

function GoToFile() {
  const [files, setFiles] = useState<readonly string[]>([]);
  useEffect(() => void bench.allFiles().then(setFiles), []);
  const choices = useMemo(
    () => files.map((path) => ({ id: path, label: fileName(path), hint: parent(path), mark: <Mark path={path} />, run: () => void bench.openFile(path) })),
    [files],
  );
  return <Picker label="Go to file" placeholder="Name of a file" choices={choices} empty="No file with this name." onClose={() => bench.set({ asking: null })} />;
}

function GoToLine() {
  const close = () => bench.set({ asking: null });
  return (
    <div className="picker-back" onPointerDown={(e) => e.target === e.currentTarget && close()}>
      <form
        className="picker"
        role="dialog"
        aria-label="Go to line"
        onSubmit={(e) => {
          e.preventDefault();
          const line = Number(new FormData(e.currentTarget).get("line"));
          close();
          bench.goTo(line);
        }}
      >
        <input autoFocus name="line" inputMode="numeric" placeholder="Line number" aria-label="Line number" onKeyDown={(e) => e.key === "Escape" && close()} />
      </form>
    </div>
  );
}

/** Code mode: files on the left, the editor with its tabs in the middle, a real terminal below. */
export function Ide({ switcher, hidden }: { switcher: ReactNode; hidden: boolean }) {
  const s = useStore(code);
  const right = useStore(beside);
  const side = usePaneWidth("void.explorer-width.v1", 236, 170, 460);
  useEffect(() => void bench.start(), []);
  const shows = s.sideOpen && s.folder !== null;
  return (
    <section className="ide" aria-label="Code" hidden={hidden} style={{ "--explorer-w": `${side.width}px` } as CSSProperties}>
      <header className="ide-top">
        {switcher}
        <FolderButton />
        <div className="ide-toggles" role="toolbar" aria-label="Panes">
          <button type="button" className={shows ? "icon-btn on" : "icon-btn"} aria-pressed={shows} disabled={!s.folder} title="Side menu (Ctrl+B)" aria-label="Side menu" onClick={() => bench.set({ sideOpen: !s.sideOpen })}>
            <PanelLeft size={16} aria-hidden />
          </button>
          <button type="button" className={s.terminalOpen ? "icon-btn on" : "icon-btn"} aria-pressed={s.terminalOpen} title="Terminal (Ctrl+`)" aria-label="Terminal" onClick={() => bench.set({ terminalOpen: !s.terminalOpen })}>
            <PanelBottom size={16} aria-hidden />
          </button>
          <button type="button" className={right === "none" ? "icon-btn" : "icon-btn on"} aria-pressed={right !== "none"} title="Chat and persona (Ctrl+Alt+B)" aria-label="Chat and persona" onClick={() => beside.set(BESIDES[right])}>
            <PanelRight size={16} aria-hidden />
          </button>
        </div>
      </header>
      <div className="ide-body">
        {shows && (
          <aside className="ide-side" aria-label="Side menu">
            <div className="ide-side-tabs" role="tablist" aria-label="Side menu">
              <button type="button" role="tab" aria-selected={s.side === "files"} className={s.side === "files" ? "on" : undefined} onClick={() => bench.set({ side: "files" })}>
                <Files size={14} aria-hidden /> Files
              </button>
              <button type="button" role="tab" aria-selected={s.side === "search"} className={s.side === "search" ? "on" : undefined} title="Find in all files (Ctrl+Shift+F)" onClick={() => bench.set({ side: "search" })}>
                <Search size={14} aria-hidden /> Search
              </button>
              <button type="button" className="icon-btn" title="Hide the side menu (Ctrl+B)" aria-label="Hide the side menu" onClick={() => bench.set({ sideOpen: false })}>
                <X size={14} aria-hidden />
              </button>
            </div>
            {s.side === "files" ? <Explorer /> : <SearchPane />}
            <div className="pane-resizer" role="separator" aria-orientation="vertical" aria-label="Resize the side menu" onPointerDown={side.onResizeStart} />
          </aside>
        )}
        <div className="ide-main">
          {s.folder ? <Editing s={s} /> : <Welcome />}
          <TerminalPane />
        </div>
      </div>
      <StatusLine s={s} />
      {!hidden && s.asking === "file" && s.folder && <GoToFile />}
      {!hidden && s.asking === "line" && <GoToLine />}
      {!hidden && s.asking === "project" && <NewProject />}
    </section>
  );
}

