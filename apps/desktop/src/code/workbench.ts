import type { CodeEntry, CodeFolder, CodeHit, CodeKind, CodeOpened, CodeContext } from "../../electron/bridge";
import type { monaco as Monaco } from "./monaco";
import { applyBlock } from "./apply";
import { canPreview, languageOf, quoted, runCommand, viewOnly } from "./languages";
import { activeTab, code, cursor, EMPTY, fileName, lastOpen, parent, tabId, type CodeState, type Tab, type TabKind } from "./state";
import { terminals } from "./terminals";

/**
 * Everything code mode does. The screen only shows `code` and calls these, so that the menus, the keyboard, the chat
 * and the buttons all go the same way.
 */

type Editor = Monaco.editor.IStandaloneCodeEditor;
type Model = Monaco.editor.ITextModel;
interface Open {
  model: Model;
  /** The version of the text that is on the disk. */
  saved: number;
  changed: number | null;
  view: Monaco.editor.ICodeEditorViewState | null;
}

const before = lastOpen();
const open = new Map<string, Open>();
let editor: Editor | null = null;
let shown: string | null = null;
let files: string[] | null = null;
let loading: Promise<typeof Monaco> | null = null;
/** When something was last written from here, so that the watcher's echo of it draws nothing twice. */
let wrote = 0;
let started = false;

const bridge = () => window.void.code;
const patch = (next: Partial<CodeState>) => code.set((s) => ({ ...s, ...next }));
const say = (text: string, bad = false) => patch({ note: { text, bad } });
export const clearNote = () => patch({ note: null });

/** The editor is large, so it is read from the disk only when code mode is used. */
export function editorCode(): Promise<typeof Monaco> {
  loading ??= import("./monaco").then((m) => m.monaco);
  loading.catch(() => {
    // V.O.I.D. was updated while this window was open. The next try reads it again.
    loading = null;
    say("The editor could not be loaded. Close V.O.I.D. and start it again.", true);
  });
  return loading;
}

async function ask<T>(what: Promise<{ ok: true; value: T } | { ok: false; error: string }>): Promise<T | null> {
  const r = await what;
  if (r.ok) return r.value;
  say(r.error, true);
  return null;
}

// Folders

export async function start(): Promise<void> {
  if (started) return;
  started = true;
  bridge().onChanged((id) => {
    if (id !== code.get().folder?.id) return;
    void refresh();
    // A page may use what another program wrote.
    if (Date.now() - wrote > 1_500) code.set((s) => ({ ...s, rev: s.rev + 1 }));
  });
  bridge().onSaveAll(() => {
    void saveAll().then((good) => {
      if (good) void window.void.quit();
    });
  });
  addEventListener("beforeunload", (e) => {
    if (code.get().dirty.length > 0) e.preventDefault();
  });
  if (code.get().folder || !before) return;
  const r = await bridge().openFolder(before.folder);
  // Something else was opened while this was asked.
  if (!r.ok || code.get().folder) return;
  await show(r.value);
  for (const t of before.tabs) await openFile(t.path, { kind: t.kind, front: false, quiet: true });
  const front = before.active && code.get().tabs.some((t) => t.id === before.active) ? before.active : (code.get().tabs[0]?.id ?? null);
  patch({ active: front });
}

/** Nothing unsaved is thrown away: changes are saved first, or the folder stays open. */
async function leave(): Promise<boolean> {
  if (code.get().dirty.length > 0 && !(await saveAll())) return false;
  for (const o of open.values()) o.model.dispose();
  open.clear();
  files = null;
  shown = null;
  return true;
}

async function show(folder: CodeFolder): Promise<boolean> {
  const now = code.get();
  if (now.folder?.id === folder.id) return true;
  if (!(await leave())) return false;
  code.set((s) => ({ ...EMPTY, side: "files", sideOpen: s.sideOpen, terminalOpen: s.terminalOpen, wrap: s.wrap, minimap: s.minimap, rev: s.rev + 1, folder }));
  await list("");
  return true;
}

export async function openFolder(id?: string): Promise<void> {
  const folder = await ask<CodeFolder | null>(id ? bridge().openFolder(id) : bridge().pickFolder());
  if (folder && (await show(folder))) patch({ sideOpen: true });
}

export async function closeFolder(): Promise<void> {
  if (await leave()) code.set((s) => ({ ...EMPTY, sideOpen: s.sideOpen, wrap: s.wrap, minimap: s.minimap }));
}

async function showOpened(opened: CodeOpened): Promise<void> {
  if (!(await show(opened.folder))) return;
  // The finished thing first, with its files in the tabs beside it.
  const main = opened.main;
  if (main) await openFile(main, { kind: canPreview(main) ? "view" : "file" });
  for (const path of opened.files) await openFile(path, { front: false, quiet: true });
}

/** Something V.O.I.D. made: its folder, all its files and the thing itself. */
export async function openMade(path: string): Promise<void> {
  const opened = await ask(bridge().openMade(path));
  if (opened) await showOpened(opened);
}

export async function pickFile(): Promise<void> {
  const opened = await ask<CodeOpened | null>(bridge().pickFile());
  if (opened) await showOpened(opened);
}

export async function createProject(name: string, kind: CodeKind): Promise<boolean> {
  const opened = await ask(bridge().create(name, kind));
  if (!opened) return false;
  await showOpened(opened);
  patch({ sideOpen: true, asking: null });
  return true;
}

async function list(path: string): Promise<void> {
  const folder = code.get().folder;
  if (!folder) return;
  const r = await bridge().list(folder.id, path);
  if (code.get().folder?.id !== folder.id) return;
  code.set((s) => {
    const tree: Record<string, readonly CodeEntry[]> = { ...s.tree };
    if (r.ok) tree[path] = r.value;
    else delete tree[path];
    return { ...s, tree };
  });
}

export function toggleDir(path: string): void {
  const s = code.get();
  if (s.expanded.includes(path)) return patch({ expanded: s.expanded.filter((p) => p !== path) });
  patch({ expanded: [...s.expanded, path] });
  void list(path);
}

export const collapseAll = () => patch({ expanded: [] });

/** Something in the folder changed, here or in another program. */
export async function refresh(): Promise<void> {
  files = null;
  const s = code.get();
  if (!s.folder) return;
  await Promise.all(["", ...s.expanded].map(list));
  for (const path of [...open.keys()]) await reread(path);
}

/** A file that another program changed is read again, unless it has changes of its own here. */
async function reread(path: string): Promise<void> {
  const folder = code.get().folder;
  const o = open.get(path);
  if (!folder || !o || code.get().dirty.includes(path)) return;
  const r = await bridge().read(folder.id, path);
  if (!r.ok || r.value.text === null || r.value.changed === o.changed || code.get().dirty.includes(path)) return;
  o.changed = r.value.changed;
  if (r.value.text === o.model.getValue()) return;
  o.model.pushEditOperations([], [{ range: o.model.getFullModelRange(), text: r.value.text }], () => null);
  o.saved = o.model.getAlternativeVersionId();
  mark(path);
}

export async function allFiles(): Promise<string[]> {
  const folder = code.get().folder;
  if (!folder) return [];
  files ??= (await ask(bridge().files(folder.id))) ?? [];
  return files;
}

export async function search(query: string, exactCase: boolean): Promise<CodeHit[]> {
  const folder = code.get().folder;
  return folder ? ((await ask(bridge().search(folder.id, query, exactCase))) ?? []) : [];
}

// Files and tabs

function addTab(kind: TabKind, path: string, front: boolean): void {
  const id = tabId(kind, path);
  code.set((s) => {
    const has = s.tabs.some((t) => t.id === id);
    const at = s.tabs.findIndex((t) => t.id === s.active);
    const tabs = has ? s.tabs : front && at >= 0 ? [...s.tabs.slice(0, at + 1), { id, kind, path }, ...s.tabs.slice(at + 1)] : [...s.tabs, { id, kind, path }];
    return { ...s, tabs, active: front ? id : s.active };
  });
}

/** Reads a file into the editor. False when it cannot be edited here; `shut` then says why. */
async function load(path: string, quiet = false): Promise<boolean> {
  const folder = code.get().folder;
  if (!folder) return false;
  if (open.has(path)) return true;
  const r = await bridge().read(folder.id, path);
  if (!r.ok) {
    if (!quiet) say(r.error, true);
    return false;
  }
  if (r.value.text === null) {
    patch({ shut: { ...code.get().shut, [path]: r.value.why ?? "This file cannot be edited here." } });
    return true;
  }
  if (r.value.why && !quiet) say(r.value.why);
  const monaco = await editorCode();
  if (code.get().folder?.id !== folder.id || open.has(path)) return open.has(path);
  const uri = monaco.Uri.from({ scheme: "file", authority: folder.id, path: `/${path}` });
  monaco.editor.getModel(uri)?.dispose();
  const model = monaco.editor.createModel(r.value.text, languageOf(path).id, uri);
  open.set(path, { model, saved: model.getAlternativeVersionId(), changed: r.value.changed, view: null });
  model.onDidChangeContent(() => mark(path));
  return true;
}

function mark(path: string): void {
  const o = open.get(path);
  if (!o) return;
  const dirty = o.model.getAlternativeVersionId() !== o.saved;
  const s = code.get();
  if (dirty !== s.dirty.includes(path)) patch({ dirty: dirty ? [...s.dirty, path] : s.dirty.filter((p) => p !== path) });
}

export async function openFile(path: string, how: { kind?: TabKind; front?: boolean; line?: number; column?: number; quiet?: boolean } = {}): Promise<void> {
  const { front = true, quiet = false } = how;
  const kind = how.kind ?? (viewOnly(path) ? "view" : "file");
  if (kind === "file" && !(await load(path, quiet))) return;
  addTab(kind, path, front);
  if (front) reveal(path);
  if (how.line && kind === "file") {
    // The editor takes the new text over after this tab is drawn.
    setTimeout(() => {
      editor?.revealLineInCenter(how.line ?? 1);
      editor?.setPosition({ lineNumber: how.line ?? 1, column: how.column ?? 1 });
      editor?.focus();
    }, 60);
  }
}

/** Open the folders above a file, so that the tree shows where it is. */
function reveal(path: string): void {
  const need: string[] = [];
  for (let dir = parent(path); dir; dir = parent(dir)) need.unshift(dir);
  const missing = need.filter((d) => !code.get().expanded.includes(d));
  if (missing.length === 0) return;
  patch({ expanded: [...code.get().expanded, ...missing] });
  for (const dir of missing) void list(dir);
}

export const activate = (id: string) => patch({ active: id });

export async function closeTab(id: string): Promise<void> {
  const s = code.get();
  const tab = s.tabs.find((t) => t.id === id);
  if (!tab) return;
  if (tab.kind === "file" && s.dirty.includes(tab.path) && !(await save(tab.path))) return;
  if (tab.kind === "diff") dropProposal(tab.path);
  code.set((c) => {
    const at = c.tabs.findIndex((t) => t.id === id);
    const tabs = c.tabs.filter((t) => t.id !== id);
    return { ...c, tabs, active: c.active === id ? (tabs[Math.min(at, tabs.length - 1)]?.id ?? null) : c.active };
  });
  if (tab.kind === "file") {
    if (shown === tab.path) shown = null;
    open.get(tab.path)?.model.dispose();
    open.delete(tab.path);
  }
}

export async function closeOthers(id: string): Promise<void> {
  for (const t of code.get().tabs) if (t.id !== id) await closeTab(t.id);
}

export async function closeAll(): Promise<void> {
  for (const t of code.get().tabs) await closeTab(t.id);
}

export function step(by: number): void {
  const { tabs, active } = code.get();
  const at = tabs.findIndex((t) => t.id === active);
  const next = tabs[(at + by + tabs.length) % tabs.length];
  if (next) activate(next.id);
}

export async function save(path?: string): Promise<boolean> {
  const { folder, dirty } = code.get();
  const wanted = path ?? activeTab(code.get())?.path;
  const o = wanted ? open.get(wanted) : undefined;
  if (!folder || !wanted || !o) return true;
  if (!dirty.includes(wanted) && o.changed !== null) return true;
  const version = o.model.getAlternativeVersionId();
  wrote = Date.now();
  const written = await ask(bridge().write(folder.id, wanted, o.model.getValue(), o.changed));
  if (!written) return false;
  if (written.conflict) {
    // The next save writes this version over the other one: the owner was told.
    o.changed = null;
    say(`${fileName(wanted)} was changed by another program. Save again to keep this version.`, true);
    return false;
  }
  o.changed = written.changed;
  o.saved = version;
  mark(wanted);
  code.set((s) => ({ ...s, rev: s.rev + 1, note: null }));
  return true;
}

export async function saveAll(): Promise<boolean> {
  let good = true;
  for (const path of code.get().dirty) good = (await save(path)) && good;
  return good;
}

export async function make(path: string, dir: boolean): Promise<boolean> {
  const folder = code.get().folder;
  if (!folder) return false;
  const made = await ask(bridge().make(folder.id, path.trim().replaceAll("\\", "/"), dir));
  if (made === null) return false;
  files = null;
  await list(parent(made));
  reveal(made);
  if (dir) toggleDir(made);
  else await openFile(made);
  return true;
}

export async function rename(path: string, to: string): Promise<void> {
  const folder = code.get().folder;
  if (!folder || path === to || !to.trim()) return;
  // Everything below a folder moves with it, so nothing may be left unsaved.
  const inside = (p: string) => p === path || p.startsWith(`${path}/`);
  for (const p of code.get().dirty.filter(inside)) if (!(await save(p))) return;
  const made = await ask(bridge().rename(folder.id, path, to));
  if (made === null) return;
  const moved = code.get().tabs.filter((t) => inside(t.path));
  const front = code.get().active;
  for (const t of moved) await closeTab(t.id);
  for (const t of moved) await openFile(made + t.path.slice(path.length), { kind: t.kind, front: t.id === front, quiet: true });
  await refresh();
}

export async function trash(path: string): Promise<void> {
  const folder = code.get().folder;
  if (!folder) return;
  const inside = (p: string) => p === path || p.startsWith(`${path}/`);
  if ((await bridge().trash(folder.id, path)).ok) {
    code.set((s) => ({ ...s, dirty: s.dirty.filter((p) => !inside(p)) }));
    for (const t of code.get().tabs.filter((t) => inside(t.path))) await closeTab(t.id);
    say(`${fileName(path)} is in the recycle bin.`);
    await refresh();
  } else say(`${fileName(path)} could not be moved to the recycle bin.`, true);
}

export async function revealInWindows(path: string): Promise<void> {
  const folder = code.get().folder;
  if (folder) await ask(bridge().reveal(folder.id, path));
}

export async function openOutside(path: string): Promise<void> {
  const folder = code.get().folder;
  if (folder && (await saveAll())) await ask(bridge().openOutside(folder.id, path));
}

// The editor

export async function attach(place: HTMLElement): Promise<() => void> {
  const monaco = await editorCode();
  const s = code.get();
  const made = monaco.editor.create(place, {
    model: null,
    automaticLayout: true,
    fontFamily: '"Cascadia Code", "JetBrains Mono", Consolas, monospace',
    fontSize: 13,
    lineHeight: 20,
    fontLigatures: true,
    minimap: { enabled: s.minimap },
    wordWrap: s.wrap ? "on" : "off",
    smoothScrolling: true,
    cursorSmoothCaretAnimation: "on",
    cursorBlinking: "smooth",
    renderLineHighlight: "all",
    bracketPairColorization: { enabled: false },
    guides: { indentation: true, bracketPairs: false },
    padding: { top: 12, bottom: 12 },
    scrollBeyondLastLine: false,
    stickyScroll: { enabled: true },
    tabSize: 2,
    detectIndentation: true,
    linkedEditing: true,
    fixedOverflowWidgets: true,
    hideCursorInOverviewRuler: true,
    overviewRulerBorder: false,
    // The window's own menu is used, which can also paste.
    contextmenu: false,
  });
  editor = made;
  const where = () => {
    const sel = made.getModel() ? made.getSelection() : null;
    cursor.set({ line: sel?.positionLineNumber ?? 1, column: sel?.positionColumn ?? 1, selected: sel ? (made.getModel()?.getValueInRange(sel).length ?? 0) : 0 });
  };
  made.onDidChangeCursorSelection(where);
  let last: CodeState | null = null;
  const draw = () => {
    const now = code.get();
    const tab = activeTab(now);
    const path = tab?.kind === "file" && open.has(tab.path) ? tab.path : null;
    if (path !== shown) {
      if (shown) {
        const old = open.get(shown);
        if (old) old.view = made.saveViewState();
      }
      shown = path;
      const next = path ? open.get(path) : undefined;
      made.setModel(next?.model ?? null);
      if (next?.view) made.restoreViewState(next.view);
      if (next) made.focus();
      where();
    }
    if (last?.wrap !== now.wrap || last?.minimap !== now.minimap || last?.folder !== now.folder)
      made.updateOptions({ wordWrap: now.wrap ? "on" : "off", minimap: { enabled: now.minimap }, readOnly: now.folder?.readOnly ?? false });
    last = now;
  };
  draw();
  const off = code.subscribe(draw);
  return () => {
    off();
    if (shown) {
      const old = open.get(shown);
      if (old) old.view = made.saveViewState();
    }
    shown = null;
    if (editor === made) editor = null;
    made.dispose();
  };
}

/** One of the editor's own commands, such as "editor.action.formatDocument". */
export function tell(action: string): void {
  editor?.focus();
  editor?.trigger("menu", action, null);
}

export function goTo(line: number): void {
  if (!editor) return;
  const at = Math.min(Math.max(1, Math.floor(line) || 1), editor.getModel()?.getLineCount() ?? 1);
  editor.revealLineInCenter(at);
  editor.setPosition({ lineNumber: at, column: 1 });
  editor.focus();
}

export const focusEditor = () => editor?.focus();
export const editing = () => editor?.hasTextFocus() ?? false;

/** What is selected, for the line above the message box and the bar of Ctrl+K. */
export function selection(): { from: number; to: number } | null {
  const sel = editor?.getModel() ? editor.getSelection() : null;
  return sel && !sel.isEmpty() ? { from: sel.startLineNumber, to: sel.endLineNumber } : null;
}

// Changes the model wrote

export function modelFor(path: string): Model | null {
  return open.get(path)?.model ?? null;
}

/** Several files of one answer: each in its own tab, the first in front. */
export async function proposeAll(blocks: readonly { path: string; text: string }[]): Promise<void> {
  // Two pieces for the same file belong together.
  const files = new Map<string, string>();
  for (const b of blocks) files.set(b.path, files.has(b.path) ? `${files.get(b.path)}\n${b.text}` : b.text);
  for (const [path, text] of files) await propose(path, text);
  const first = [...files.keys()].find((p) => code.get().proposals[p]);
  if (first) activate(tabId("diff", first));
}

/** Show new text for a file beside what it is now. Nothing is saved until the owner takes it. */
export async function propose(path: string, block: string): Promise<void> {
  const s = code.get();
  if (!s.folder) return say("Open a folder first, then take the change.", true);
  const there = (await allFiles()).includes(path) || open.has(path);
  if (there && !(await load(path))) return;
  const old = open.get(path)?.model.getValue() ?? "";
  if (there && !open.has(path)) return say(`${fileName(path)} cannot be edited here.`, true);
  const { text, missed } = applyBlock(old, block);
  if (there && text === old.replace(/\r\n/g, "\n")) return say(missed ? "This change no longer fits the file." : `${fileName(path)} has this already.`, missed > 0);
  const note = missed ? `${missed} ${missed === 1 ? "part" : "parts"} did not fit the file and ${missed === 1 ? "is" : "are"} left out.` : null;
  patch({ proposals: { ...code.get().proposals, [path]: { text, fresh: !there, note } } });
  addTab("diff", path, true);
}

function dropProposal(path: string): void {
  code.set((s) => ({ ...s, proposals: Object.fromEntries(Object.entries(s.proposals).filter(([p]) => p !== path)) }));
}

/** `text` is what stands on the right side, which can be edited before it is taken. */
export async function take(path: string, text: string): Promise<void> {
  const { folder, proposals } = code.get();
  const proposal = proposals[path];
  if (!folder || !proposal) return;
  if (proposal.fresh) {
    wrote = Date.now();
    const written = await ask(bridge().write(folder.id, path, text, null));
    if (!written) return;
    files = null;
    await list(parent(path));
    if (!(await load(path))) return;
  } else {
    // Its tab may have been closed since.
    if (!(await load(path))) return;
    const model = open.get(path)?.model;
    if (!model) return;
    // As one step, so that a single undo brings the old text back.
    model.pushStackElement();
    model.pushEditOperations([], [{ range: model.getFullModelRange(), text }], () => null);
    model.pushStackElement();
    if (!(await save(path))) return;
  }
  await closeTab(tabId("diff", path));
  await openFile(path);
}

/** Everything that was suggested. `front` is the one on screen, which may have been edited. */
export async function takeAll(front: string, text: string): Promise<void> {
  for (const [path, p] of Object.entries(code.get().proposals)) await take(path, path === front ? text : p.text);
  const page = code.get().tabs.find((t) => t.kind === "file" && /\.html?$/i.test(t.path));
  if (page) await openFile(page.path);
}

export const leaveProposal = (path: string) => closeTab(tabId("diff", path));

/** Ctrl+K: the selected lines, or the whole of a short file, changed as asked. */
export async function change(wish: string): Promise<void> {
  const path = shown;
  const o = path ? open.get(path) : undefined;
  if (!editor || !path || !o) return say("Open a file first.", true);
  const model = o.model;
  const text = model.getValue().replace(/\r\n/g, "\n");
  const sel = editor.getSelection();
  const lines = text.split("\n");
  let from = sel?.startLineNumber ?? 1;
  let to = sel?.endLineNumber ?? 1;
  if (sel && !sel.isEmpty() && sel.endColumn === 1 && to > from) to -= 1;
  if (!sel || sel.isEmpty()) {
    if (lines[from - 1]?.trim()) {
      if (lines.length <= 160) [from, to] = [1, lines.length];
      else {
        while (from > 1 && lines[from - 2]?.trim()) from -= 1;
        while (to < lines.length && lines[to]?.trim()) to += 1;
      }
    }
  }
  patch({ busy: true, note: null });
  const r = await bridge().edit({ path, text, from, to, ask: wish, model: localStorage.getItem("void.model.v1") || "auto" });
  patch({ busy: false });
  if (!r.ok) return say(r.error, true);
  const made = [...lines.slice(0, from - 1), ...(r.value.text ? r.value.text.split("\n") : []), ...lines.slice(to)].join("\n");
  if (made === text) return say("Nothing needed to change.");
  patch({ asking: null, proposals: { ...code.get().proposals, [path]: { text: made, fresh: false, note: null } } });
  addTab("diff", path, true);
}

const MOST = 60_000;

/** What the chat is told with the next message, or null when no folder is open. */
export async function context(): Promise<CodeContext | null> {
  const s = code.get();
  if (!s.folder) return null;
  const path = activeTab(s)?.path ?? null;
  const model = path ? open.get(path)?.model : undefined;
  const picked = editor?.getModel() === model ? editor?.getSelection() : null;
  const selected = model && picked && !picked.isEmpty() ? model.getValueInRange(picked) : null;
  let text = model?.getValue().replace(/\r\n/g, "\n") ?? null;
  if (text && text.length > MOST) {
    const at = model?.getOffsetAt({ lineNumber: cursor.get().line, column: 1 }) ?? 0;
    const from = Math.max(0, Math.min(at - MOST / 2, text.length - MOST));
    text = text.slice(from, from + MOST);
  }
  const all = await allFiles();
  return { folder: s.folder.name, files: all.slice(0, 200), path, text, selected: selected ? selected.slice(0, 20_000) : null };
}

// Running

export async function run(): Promise<void> {
  const s = code.get();
  const tab: Tab | null = activeTab(s);
  if (!s.folder || !tab) return say("Open a file to run it.", true);
  if (!(await saveAll())) return;
  const command = runCommand(tab.path, await projectFiles());
  if (!command) return void (await openFile(tab.path, { kind: "view" }));
  patch({ terminalOpen: true });
  await terminals.type(s.folder.id, command);
}

/** A new terminal in one of the folders. */
export async function terminalIn(path: string): Promise<void> {
  const folder = code.get().folder;
  patch({ terminalOpen: true });
  if ((await terminals.start(folder?.id ?? null)) && path) await terminals.type(folder?.id ?? null, `cd ${quoted(path)}`);
}

/** Which of the files that decide how something is run are there. */
async function projectFiles(): Promise<string[]> {
  const folder = code.get().folder;
  if (!folder) return [];
  const has: string[] = [];
  const top = (code.get().tree[""] ?? []).map((e) => e.name);
  if (top.includes("Cargo.toml")) has.push("Cargo.toml");
  for (const venv of [".venv", "venv"])
    if (top.includes(venv) && (await bridge().list(folder.id, `${venv}/Scripts`)).ok) has.push(`${venv}/Scripts/python.exe`);
  return has;
}

export const set = patch;
