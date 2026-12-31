import type { OverviewOut, VoidEvent } from "@void/contracts";
import { createStore } from "./store";

export interface Overview extends OverviewOut {
  /** False until the first answer, so that "nothing yet" and "not known yet" are told apart. */
  loaded: boolean;
  error: string | null;
}

const EMPTY: Overview = { conversations: 0, projects: [], runs: [], schedules: [], loaded: false, error: null };
const SETTLE_MS = 150;
const FALLBACK_MS = 30_000;

/** Chats, tasks, runs and schedules: asked for once and shared by the inbox, the status bar and the Tasks page. */
export const overview = createStore<Overview>(EMPTY);

let busy: Promise<void> | null = null;
let again = false;
let shown = "";

/** One request at a time; however many ask meanwhile, one more follows. */
export function reloadOverview(): Promise<void> {
  if (busy) {
    again = true;
    return busy;
  }
  busy = (async () => {
    do {
      again = false;
      const r = await window.void.overview();
      if (r.ok) {
        const text = JSON.stringify(r.value);
        if (text !== shown || overview.get().error) {
          shown = text;
          overview.set({ ...r.value, loaded: true, error: null });
        }
      } else overview.set((o) => (o.error === r.error ? o : { ...o, error: r.error }));
    } while (again);
  })().finally(() => {
    busy = null;
  });
  return busy;
}

function matters(e: VoidEvent): boolean {
  return (e.type.startsWith("project.") && e.type !== "project.step") || e.type.startsWith("conversation.");
}

/** Keeps it up to date from the event stream. The slow timer only covers what sends no event. */
export function followOverview(subscribe: (fn: (e: VoidEvent) => void) => () => void): () => void {
  let timer: ReturnType<typeof setTimeout> | null = null;
  void reloadOverview();
  const off = subscribe((e) => {
    if (!matters(e) || timer) return;
    timer = setTimeout(() => {
      timer = null;
      void reloadOverview();
    }, SETTLE_MS);
  });
  const slow = setInterval(() => void reloadOverview(), FALLBACK_MS);
  return () => {
    off();
    clearInterval(slow);
    if (timer) clearTimeout(timer);
  };
}
