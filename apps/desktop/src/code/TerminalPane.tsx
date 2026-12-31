import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { ChevronDown, Eraser, Plus, SquareTerminal, X } from "lucide-react";
import { useEffect, useRef, useState, type MouseEvent, type PointerEvent as ReactPointerEvent } from "react";
import { openMenuAt } from "../menu/ContextMenu";
import { useStore } from "../store";
import { code } from "./state";
import { terminals } from "./terminals";
import * as bench from "./workbench";

const KEY = "void.terminal-height.v1";
const LEAST = 120;

function theme() {
  const accent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#ffe014";
  return {
    background: "#000000",
    foreground: "#d0d3d6",
    cursor: accent,
    cursorAccent: "#000000",
    selectionBackground: `${accent}44`,
    black: "#1a1c1e",
    red: "#ff5c6c",
    green: "#3ddc97",
    yellow: "#e6c84a",
    blue: "#4da3ff",
    magenta: "#c084fc",
    cyan: "#4fd6e6",
    white: "#d0d3d6",
    brightBlack: "#6d757d",
    brightRed: "#ff8a95",
    brightGreen: "#7af0bd",
    brightYellow: "#ffe27a",
    brightBlue: "#8cc4ff",
    brightMagenta: "#d9b3ff",
    brightCyan: "#9beef8",
    brightWhite: "#ffffff",
  };
}

/** One shell. It keeps running while another one is in front. */
function Screen({ id, front }: { id: string; front: boolean }) {
  const place = useRef<HTMLDivElement>(null);
  const term = useRef<Terminal | null>(null);
  const fit = useRef<() => void>(() => undefined);
  useEffect(() => {
    const el = place.current;
    if (!el) return;
    const made = new Terminal({
      theme: theme(),
      fontFamily: '"Cascadia Mono", "Cascadia Code", Consolas, monospace',
      fontSize: 13,
      lineHeight: 1.25,
      cursorBlink: true,
      scrollback: 8_000,
      allowProposedApi: false,
    });
    const addon = new FitAddon();
    made.loadAddon(addon);
    made.open(el);
    term.current = made;
    fit.current = () => {
      if (el.clientWidth < 40 || el.clientHeight < 30) return;
      addon.fit();
    };
    fit.current();
    void window.void.code.resizeTerminal(id, made.cols, made.rows);
    const quiet = terminals.watch(id, (text) => made.write(text));
    const keys = made.onData((text) => void window.void.code.writeTerminal(id, text));
    const size = made.onResize(({ cols, rows }) => void window.void.code.resizeTerminal(id, cols, rows));
    made.attachCustomKeyEventHandler((e) => {
      if (e.type !== "keydown" || !e.ctrlKey) return true;
      const key = e.key.toLowerCase();
      // As in Windows' own terminal: Ctrl+C copies when something is marked, and stops the program otherwise.
      if (key === "c" && made.hasSelection()) {
        void window.void.copyText(made.getSelection());
        made.clearSelection();
        return false;
      }
      return key !== "v";
    });
    const watcher = new ResizeObserver(() => fit.current());
    watcher.observe(el);
    const palette = new MutationObserver(() => {
      made.options.theme = theme();
    });
    palette.observe(document.documentElement, { attributes: true, attributeFilter: ["data-palette"] });
    return () => {
      palette.disconnect();
      watcher.disconnect();
      quiet();
      keys.dispose();
      size.dispose();
      made.dispose();
      term.current = null;
    };
  }, [id]);
  useEffect(() => {
    if (!front) return;
    fit.current();
    term.current?.focus();
  }, [front]);
  const menu = (e: MouseEvent) => {
    const marked = term.current?.getSelection() ?? "";
    openMenuAt(
      e,
      [
        { label: "Copy", off: !marked, run: () => void window.void.copyText(marked) },
        {
          label: "Paste",
          run: () => {
            term.current?.focus();
            void window.void.press("paste");
          },
        },
        { label: "Select all", run: () => term.current?.selectAll() },
        null,
        { label: "Clear", run: terminals.clear },
        { label: "Close this terminal", run: () => void terminals.kill(id) },
      ],
      "Terminal",
    );
  };
  return <div ref={place} className="term-screen" hidden={!front} onContextMenu={menu} />;
}

export function TerminalPane() {
  const { terminalOpen, folder } = useStore(code);
  const { list, active, error } = useStore(terminals.state);
  const [height, setHeight] = useState(() => Math.max(LEAST, Number(localStorage.getItem(KEY)) || 230));
  const folderId = folder?.id ?? null;
  const empty = list.length === 0;
  // Every folder has its own terminal; the ones of other folders keep running.
  useEffect(() => {
    if (!terminalOpen) return;
    const mine = terminals.state.get().list.filter((t) => t.folder === folderId);
    if (mine.length === 0) void terminals.start(folderId);
    else if (!mine.some((t) => t.id === terminals.state.get().active)) terminals.focus(mine.at(-1)?.id ?? "");
  }, [terminalOpen, folderId]);
  const had = useRef(false);
  useEffect(() => {
    // The last one was closed: nothing is left to show.
    if (had.current && empty) bench.set({ terminalOpen: false });
    had.current = !empty;
  }, [empty]);

  const drag = (e: ReactPointerEvent) => {
    e.preventDefault();
    const from = e.clientY;
    const start = height;
    const most = innerHeight * 0.7;
    let last = start;
    document.body.classList.add("resizing");
    const move = (ev: PointerEvent) => setHeight((last = Math.min(most, Math.max(LEAST, start + from - ev.clientY))));
    const up = () => {
      document.body.classList.remove("resizing");
      localStorage.setItem(KEY, String(Math.round(last)));
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const more = async (e: MouseEvent) => {
    const kept = { ...e, type: "click", currentTarget: e.currentTarget, preventDefault: () => undefined, stopPropagation: () => undefined } as MouseEvent;
    const shells = await window.void.code.shells();
    if (shells.ok) openMenuAt(kept, shells.value.map((s) => ({ label: s.label, run: () => void terminals.start(folderId, s.id) })), "Shells");
  };
  const hide = () => bench.set({ terminalOpen: false });

  return (
    <section className="terminal" aria-label="Terminal" hidden={!terminalOpen} style={{ height }}>
      <div className="terminal-edge" role="separator" aria-orientation="horizontal" aria-label="Resize the terminal" onPointerDown={drag} />
      <header className="terminal-bar">
        <div className="terminal-tabs" role="tablist" aria-label="Terminals">
          {list.map((t, i) => (
            <div key={t.id} className={t.id === active ? "terminal-tab on" : "terminal-tab"}>
              <button type="button" role="tab" aria-selected={t.id === active} onClick={() => terminals.focus(t.id)}>
                <SquareTerminal size={13} aria-hidden /> {t.label}
                {list.filter((x) => x.label === t.label).length > 1 && ` ${list.slice(0, i + 1).filter((x) => x.label === t.label).length}`}
                {t.code !== null && <em>ended</em>}
              </button>
              <button type="button" className="tab-close" aria-label={`Close ${t.label}`} onClick={() => void terminals.kill(t.id)}>
                <X size={12} aria-hidden />
              </button>
            </div>
          ))}
          <button type="button" className="icon-btn" title="New terminal (Ctrl+Shift+`)" aria-label="New terminal" onClick={() => void terminals.start(folderId)}>
            <Plus size={15} aria-hidden />
          </button>
          <button type="button" className="icon-btn slim" title="Choose the shell" aria-label="Choose the shell" onClick={(e) => void more(e)}>
            <ChevronDown size={13} aria-hidden />
          </button>
        </div>
        <button type="button" className="icon-btn" title="Clear" aria-label="Clear the terminal" onClick={terminals.clear}>
          <Eraser size={14} aria-hidden />
        </button>
        <button type="button" className="icon-btn" title="Hide the terminal (Ctrl+`)" aria-label="Hide the terminal" onClick={hide}>
          <ChevronDown size={16} aria-hidden />
        </button>
      </header>
      <div className="terminal-body">
        {error && empty ? (
          <p className="terminal-error" role="alert">
            {error}{" "}
            <button type="button" className="ghost small" onClick={() => void terminals.start(folderId)}>
              Try again
            </button>
          </p>
        ) : (
          list.map((t) => <Screen key={t.id} id={t.id} front={terminalOpen && t.id === active} />)
        )}
      </div>
    </section>
  );
}
