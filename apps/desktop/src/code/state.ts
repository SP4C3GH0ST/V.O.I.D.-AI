import type { CodeEntry, CodeFolder } from "../../electron/bridge";
import { createStore } from "../store";

export type TabKind = "file" | "view" | "diff";
export interface Tab {
  id: string;
  kind: TabKind;
  path: string;
}

/** What the chat or Ctrl+K wants a file to be. Shown beside the old text until it is taken or left. */
export interface Proposal {
  text: string;
  /** The file does not exist yet. */
  fresh: boolean;
  note: string | null;
}

export interface CodeState {
  folder: CodeFolder | null;
  tabs: readonly Tab[];
  active: string | null;
  /** Paths with changes that are not saved. */
  dirty: readonly string[];
  /** What is in each folder that was looked into. "" is the open folder itself. */
  tree: Readonly<Record<string, readonly CodeEntry[]>>;
  expanded: readonly string[];
  side: "files" | "search";
  sideOpen: boolean;
  terminalOpen: boolean;
  wrap: boolean;
  minimap: boolean;
  note: { text: string; bad: boolean } | null;
  proposals: Readonly<Record<string, Proposal>>;
  /** Counts up when a file was saved, so that previews are drawn again. */
  rev: number;
  /** Files that cannot be edited, and why. */
  shut: Readonly<Record<string, string>>;
  /** What is being typed: a file to go to, a command, a line, a wish for V.O.I.D., or the name of something new. */
  asking: "file" | "command" | "line" | "change" | "project" | "new" | null;
  /** The model is writing a change. */
  busy: boolean;
}

const LAYOUT = "void.code.layout.v1";
const LAST = "void.code.last.v1";
type Layout = Pick<CodeState, "sideOpen" | "terminalOpen" | "wrap" | "minimap">;
const LAYOUT_NOW: Layout = { sideOpen: true, terminalOpen: false, wrap: true, minimap: false };

function read<T>(key: string): Partial<T> {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(key) ?? "{}");
    return value && typeof value === "object" ? (value as Partial<T>) : {};
  } catch {
    return {};
  }
}

const kept = read<Layout>(LAYOUT);
const flag = (key: keyof Layout) => (typeof kept[key] === "boolean" ? kept[key] : LAYOUT_NOW[key]);

export const EMPTY: CodeState = {
  folder: null,
  tabs: [],
  active: null,
  dirty: [],
  tree: {},
  expanded: [],
  side: "files",
  sideOpen: flag("sideOpen"),
  terminalOpen: flag("terminalOpen"),
  wrap: flag("wrap"),
  minimap: flag("minimap"),
  note: null,
  proposals: {},
  rev: 0,
  shut: {},
  asking: null,
  busy: false,
};

export const code = createStore<CodeState>(EMPTY);
/** Moves with every key, so it is kept apart: only the line below the editor follows it. */
export const cursor = createStore({ line: 1, column: 1, selected: 0 });

export interface LastOpen {
  folder: string;
  tabs: Tab[];
  active: string | null;
}

/** What was open when the window was closed. Names only, never text. */
export function lastOpen(): LastOpen | null {
  const last = read<LastOpen>(LAST);
  if (typeof last.folder !== "string" || !Array.isArray(last.tabs)) return null;
  const tabs = last.tabs.filter((t) => t && typeof t.path === "string" && (t.kind === "file" || t.kind === "view"));
  return { folder: last.folder, tabs, active: typeof last.active === "string" ? last.active : null };
}

code.subscribe(() => {
  const s = code.get();
  const { sideOpen, terminalOpen, wrap, minimap } = s;
  try {
    localStorage.setItem(LAYOUT, JSON.stringify({ sideOpen, terminalOpen, wrap, minimap }));
    if (s.folder) localStorage.setItem(LAST, JSON.stringify({ folder: s.folder.id, tabs: s.tabs.filter((t) => t.kind !== "diff").slice(0, 30), active: s.active }));
    else localStorage.removeItem(LAST);
  } catch {
    // Without storage it opens empty next time.
  }
});

/** Whether the window shows the chat or the code. Remembered, and also set from the menus. */
const VIEW = "void.workbench.v1";
export const workbench = createStore<"chat" | "code">(localStorage.getItem(VIEW) === "code" ? "code" : "chat");
workbench.subscribe(() => localStorage.setItem(VIEW, workbench.get()));

/** What stands to the right of the code. */
const SIDE = "void.code.beside.v1";
const wasBeside = localStorage.getItem(SIDE);
export const beside = createStore<"chat" | "persona" | "none">(wasBeside === "persona" || wasBeside === "none" ? wasBeside : "chat");
beside.subscribe(() => localStorage.setItem(SIDE, beside.get()));

export const tabId = (kind: TabKind, path: string) => `${kind}:${path}`;
export const activeTab = (s: CodeState): Tab | null => s.tabs.find((t) => t.id === s.active) ?? null;
export const fileName = (path: string) => path.split("/").pop() ?? path;
export const parent = (path: string) => (path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "");
