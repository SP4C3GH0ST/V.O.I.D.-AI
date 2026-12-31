import { ChevronDown, ChevronRight, ChevronsDownUp, FilePlus2, FolderOpen, FolderPlus, RefreshCw } from "lucide-react";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import type { CodeEntry } from "../../electron/bridge";
import { openMenuAt } from "../menu/ContextMenu";
import { useStore } from "../store";
import { canPreview, isPage, viewOnly } from "./languages";
import { Mark } from "./Mark";
import { activeTab, code, fileName, parent } from "./state";
import * as bench from "./workbench";

/** A name being typed: for something new in a folder, or for something that is there. */
type Naming = { kind: "file" | "dir"; in: string } | { kind: "rename"; path: string } | null;

function NameField({ value, label, onDone }: { value: string; label: string; onDone: (name: string | null) => void }) {
  const field = useRef<HTMLInputElement>(null);
  const over = useRef(false);
  useEffect(() => {
    const el = field.current;
    el?.focus();
    // The name without its ending: that is the part that changes.
    el?.setSelectionRange(0, value.lastIndexOf(".") > 0 ? value.lastIndexOf(".") : value.length);
  }, [value]);
  const end = (name: string | null) => {
    if (over.current) return;
    over.current = true;
    onDone(name?.trim() || null);
  };
  return (
    <input
      ref={field}
      className="tree-name"
      defaultValue={value}
      aria-label={label}
      spellCheck={false}
      onBlur={(e) => end(e.target.value)}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Enter") end(e.currentTarget.value);
        else if (e.key === "Escape") end(null);
      }}
    />
  );
}

/** The folder that is open, as a tree. What is inside a folder is read when it is opened. */
export function Explorer() {
  const s = useStore(code);
  const [naming, setNaming] = useState<Naming>(null);
  const [asking, setAsking] = useState<string | null>(null);
  const folder = s.folder;
  const front = activeTab(s)?.path ?? null;
  const [picked, setPicked] = useState<string | null>(null);
  useEffect(() => setPicked(front), [front]);
  const wanted = s.asking === "new";
  useEffect(() => {
    if (!wanted) return;
    setNaming({ kind: "file", in: front ? parent(front) : "" });
    bench.set({ asking: null });
  }, [wanted, front]);
  if (!folder) return null;

  const inside = (kind: "file" | "dir", at: string) => {
    if (at && !s.expanded.includes(at)) bench.toggleDir(at);
    setNaming({ kind, in: at });
  };
  /** Next to what is selected, as an explorer does. */
  const here = () => (picked ? (s.tree[picked] && s.expanded.includes(picked) ? picked : parent(picked)) : "");
  const menu = (e: MouseEvent, entry: CodeEntry | null) => {
    const path = entry?.path ?? "";
    const dir = entry === null || entry.dir;
    const locked = folder.readOnly;
    if (entry) setPicked(entry.path);
    openMenuAt(
      e,
      [
        ...(dir
          ? [
              { label: "New file", off: locked, run: () => inside("file", path) },
              { label: "New folder", off: locked, run: () => inside("dir", path) },
              { label: "Open in terminal", run: () => void bench.terminalIn(path) },
              null,
            ]
          : [
              { label: "Open", run: () => void bench.openFile(path) },
              ...(canPreview(path) && !viewOnly(path) ? [{ label: "Open preview", run: () => void bench.openFile(path, { kind: "view" as const }) }] : []),
              ...(isPage(path) || viewOnly(path) ? [{ label: isPage(path) ? "Open in browser" : "Open in its own app", run: () => void bench.openOutside(path) }] : []),
              null,
            ]),
        { label: "Copy path", run: () => void window.void.copyText(entry ? `${folder.path}\\${path.replaceAll("/", "\\")}` : folder.path) },
        { label: "Show in Windows Explorer", run: () => void bench.revealInWindows(path) },
        ...(entry
          ? [null, { label: "Rename", off: locked, run: () => setNaming({ kind: "rename", path }) }, { label: "Delete", off: locked, run: () => setAsking(path) }]
          : [null, { label: "Close folder", run: () => void bench.closeFolder() }]),
      ],
      entry ? entry.name : folder.name,
    );
  };

  const field = (level: number) =>
    naming && naming.kind !== "rename" ? (
      <li className="tree-row" style={{ paddingLeft: 8 + level * 14 }}>
        <span className="tree-twist" />
        <NameField
          value=""
          label={naming.kind === "dir" ? "Name of the new folder" : "Name of the new file"}
          onDone={(name) => {
            const at = naming.in;
            setNaming(null);
            if (name) void bench.make(at ? `${at}/${name}` : name, naming.kind === "dir");
          }}
        />
      </li>
    ) : null;

  const rows = (dir: string, level: number) => (
    <ul role={level === 0 ? "tree" : "group"} aria-label={level === 0 ? folder.name : undefined}>
      {naming && naming.kind !== "rename" && naming.in === dir && field(level)}
      {(s.tree[dir] ?? []).map((entry) => {
        const open = entry.dir && s.expanded.includes(entry.path);
        if (naming?.kind === "rename" && naming.path === entry.path)
          return (
            <li key={entry.path} className="tree-row" style={{ paddingLeft: 8 + level * 14 }}>
              <span className="tree-twist" />
              <NameField
                value={entry.name}
                label={`New name for ${entry.name}`}
                onDone={(name) => {
                  setNaming(null);
                  const at = parent(entry.path);
                  if (name && name !== entry.name) void bench.rename(entry.path, at ? `${at}/${name}` : name);
                }}
              />
            </li>
          );
        const classes = ["tree-row", entry.path === picked ? "picked" : "", entry.path === front ? "front" : "", s.dirty.includes(entry.path) ? "dirty" : ""];
        return (
          <li key={entry.path} role="treeitem" aria-expanded={entry.dir ? open : undefined} aria-selected={entry.path === front}>
            <button
              type="button"
              className={classes.filter(Boolean).join(" ")}
              style={{ paddingLeft: 8 + level * 14 }}
              title={entry.path}
              onClick={() => {
                setPicked(entry.path);
                if (entry.dir) bench.toggleDir(entry.path);
                else void bench.openFile(entry.path);
              }}
              onContextMenu={(e) => menu(e, entry)}
              onKeyDown={(e) => {
                if (e.key === "F2" && !folder.readOnly) setNaming({ kind: "rename", path: entry.path });
                else if (e.key === "Delete" && !folder.readOnly) setAsking(entry.path);
              }}
            >
              <span className="tree-twist">{entry.dir && (open ? <ChevronDown size={13} aria-hidden /> : <ChevronRight size={13} aria-hidden />)}</span>
              {!entry.dir && <Mark path={entry.path} />}
              <span className="tree-label">{entry.name}</span>
            </button>
            {open && rows(entry.path, level + 1)}
          </li>
        );
      })}
      {level === 0 && s.tree[""]?.length === 0 && !naming && <li className="tree-empty">This folder is empty. Make a file, or ask V.O.I.D. to start something.</li>}
    </ul>
  );

  return (
    <div className="tree">
      <div className="tree-head">
        <strong title={folder.path}>{folder.name}</strong>
        <button type="button" className="icon-btn" title="New file" aria-label="New file" disabled={folder.readOnly} onClick={() => inside("file", here())}>
          <FilePlus2 size={14} aria-hidden />
        </button>
        <button type="button" className="icon-btn" title="New folder" aria-label="New folder" disabled={folder.readOnly} onClick={() => inside("dir", here())}>
          <FolderPlus size={14} aria-hidden />
        </button>
        <button type="button" className="icon-btn" title="Refresh" aria-label="Refresh" onClick={() => void bench.refresh()}>
          <RefreshCw size={13} aria-hidden />
        </button>
        <button type="button" className="icon-btn" title="Close all folders in the tree" aria-label="Close all folders in the tree" onClick={bench.collapseAll}>
          <ChevronsDownUp size={14} aria-hidden />
        </button>
      </div>
      <div className="tree-body" onContextMenu={(e) => menu(e, null)}>
        {rows("", 0)}
      </div>
      {asking && (
        <div className="tree-ask" role="alertdialog" aria-label="Delete">
          <p>
            Move <strong>{fileName(asking)}</strong> to the recycle bin?
          </p>
          <button
            type="button"
            className="danger small"
            autoFocus
            onClick={() => {
              setAsking(null);
              void bench.trash(asking);
            }}
          >
            Move to bin
          </button>
          <button type="button" className="ghost small" onClick={() => setAsking(null)}>
            Keep
          </button>
        </div>
      )}
      {folder.readOnly && <p className="tree-lock">These are V.O.I.D.&apos;s own files. They can be read here, not changed.</p>}
    </div>
  );
}

/** Which folder is open, and the way to another one. */
export function FolderButton() {
  const { folder } = useStore(code);
  const show = async (e: MouseEvent<HTMLButtonElement>) => {
    const at = e.currentTarget;
    const recent = await window.void.code.recent();
    const others = recent.ok ? recent.value.filter((f) => f.id !== folder?.id).slice(0, 8) : [];
    openMenuAt(
      { ...e, type: "click", currentTarget: at, preventDefault: () => undefined, stopPropagation: () => undefined } as MouseEvent,
      [
        { label: "Open folder…", run: () => void bench.openFolder() },
        { label: "New project…", run: () => bench.set({ asking: "project" }) },
        { label: "Open file…", run: () => void bench.pickFile() },
        ...(others.length > 0 ? [null, ...others.map((f) => ({ label: f.name, run: () => void bench.openFolder(f.id) }))] : []),
        ...(folder ? [null, { label: "Show in Windows Explorer", run: () => void bench.revealInWindows("") }, { label: "Close folder", run: () => void bench.closeFolder() }] : []),
      ],
      "Folders",
    );
  };
  return (
    <button type="button" className="folder-btn" title={folder?.path ?? "Open a folder"} aria-haspopup="menu" onClick={(e) => void show(e)}>
      <FolderOpen size={14} aria-hidden />
      <span>{folder?.name ?? "No folder"}</span>
      <ChevronDown size={13} aria-hidden />
    </button>
  );
}
