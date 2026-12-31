import { createStore } from "../store";

/** The open terminals. The shells run in the main process; the screen here only shows what they write. */

export interface Term {
  id: string;
  label: string;
  /** The open folder it was started in. */
  folder: string | null;
  /** Set when the shell has ended. */
  code: number | null;
}
export interface TermState {
  list: readonly Term[];
  active: string | null;
  error: string | null;
}

const KEEP = 400_000;
const state = createStore<TermState>({ list: [], active: null, error: null });
/** What a shell wrote before its screen was there to show it. */
const written = new Map<string, string>();
const screens = new Map<string, (text: string) => void>();
let listening = false;
let starting: Promise<string | null> | null = null;

function listen(): void {
  if (listening) return;
  listening = true;
  window.void.code.onTerminal(({ id, text }) => {
    const all = (written.get(id) ?? "") + text;
    written.set(id, all.length > KEEP ? all.slice(-KEEP) : all);
    screens.get(id)?.(text);
  });
  window.void.code.onTerminalEnd(({ id, code }) => {
    // A shell that was closed on purpose is gone; one that ended by itself keeps its last words.
    state.set((s) => ({ ...s, list: s.list.map((t) => (t.id === id ? { ...t, code } : t)) }));
  });
}

export const terminals = {
  state,

  async start(folder: string | null, shell: string | null = null): Promise<string | null> {
    listen();
    if (starting) return starting;
    starting = window.void.code.startTerminal(folder, shell, 100, 16).then((r) => {
      starting = null;
      if (!r.ok) {
        state.set((s) => ({ ...s, error: r.error }));
        return null;
      }
      state.set((s) => ({ list: [...s.list, { ...r.value, folder, code: null }], active: r.value.id, error: null }));
      return r.value.id;
    });
    return starting;
  },

  /** Shows what was written so far, then everything new. */
  watch(id: string, show: (text: string) => void): () => void {
    show(written.get(id) ?? "");
    screens.set(id, show);
    return () => screens.delete(id);
  },

  focus: (id: string) => state.set((s) => ({ ...s, active: id })),

  async type(folder: string | null, command: string): Promise<void> {
    const { list, active } = state.get();
    const fitting = list.filter((t) => t.folder === folder && t.code === null);
    const live = fitting.find((t) => t.id === active) ?? fitting.at(-1);
    if (live) terminals.focus(live.id);
    let id = live?.id ?? null;
    if (!id) {
      id = await terminals.start(folder);
      // The shell shows its prompt first.
      for (let i = 0; id && i < 40 && !(written.get(id) ?? "").trim(); i += 1) await new Promise((r) => setTimeout(r, 100));
      await new Promise((r) => setTimeout(r, 250));
    }
    if (id) await window.void.code.writeTerminal(id, `${command}\r`);
  },

  clear(): void {
    const { active } = state.get();
    if (!active) return;
    written.delete(active);
    screens.get(active)?.("\u001b[2J\u001b[3J\u001b[H");
    // An empty line brings the prompt back.
    void window.void.code.writeTerminal(active, "\r");
  },

  async kill(id = state.get().active): Promise<void> {
    if (!id) return;
    await window.void.code.killTerminal(id);
    written.delete(id);
    state.set((s) => {
      const list = s.list.filter((t) => t.id !== id);
      return { ...s, list, active: s.active === id ? (list.at(-1)?.id ?? null) : s.active };
    });
  },
};
