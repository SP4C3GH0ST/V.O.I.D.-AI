import { createContext } from "react";
import { createStore, type Store } from "./store";

/** The files shown beside the chat or the tasks, and which of them is in front. */
export interface Pane {
  /** The chat these files belong to; null on the Tasks page. */
  owner: string | null;
  files: readonly string[];
  active: string | null;
  open: boolean;
  /** Counts up when a file may have changed, so that it is drawn again. */
  rev: number;
}

const EMPTY: Pane = { owner: null, files: [], active: null, open: false, rev: 0 };

export const chatPane = createStore<Pane>(EMPTY);
export const taskPane = createStore<Pane>(EMPTY);
/** Where a file opens when it is clicked. */
export const PaneContext = createContext<Store<Pane>>(chatPane);

export function openIn(pane: Store<Pane>, path: string, also: readonly string[] = []): void {
  pane.set((p) => ({
    ...p,
    files: [...new Set([...p.files, ...also, path])],
    active: path,
    open: true,
    rev: p.rev + 1,
  }));
}

export function closePane(pane: Store<Pane>): void {
  pane.set((p) => (p.open ? { ...p, open: false } : p));
}

/**
 * The files of a chat, whenever they change. One that was made just now opens by itself; those of an older chat wait
 * for a click, so that going through the list does not make the window jump.
 */
export function offerFiles(pane: Store<Pane>, owner: string | null, files: readonly string[], live: boolean): void {
  pane.set((p) => {
    if (p.owner !== owner) return { owner, files, active: files.at(-1) ?? null, open: false, rev: p.rev + 1 };
    const fresh = files.filter((f) => !p.files.includes(f));
    if (fresh.length === 0) return p;
    const last = fresh.at(-1) ?? null;
    return { ...p, files: [...p.files, ...fresh], active: live || !p.active ? last : p.active, open: p.open || live, rev: p.rev + 1 };
  });
}
