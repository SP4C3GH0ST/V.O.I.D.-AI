import { ArrowUp, LoaderCircle, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { useStore } from "../store";
import { activeTab, code, fileName } from "./state";
import * as bench from "./workbench";

const QUICK = ["Fix the mistakes", "Make it simpler", "Add comments where they help"] as const;

/** Ctrl+K: say what should change. The answer comes as a suggestion beside the old text. */
export function ChangeBar() {
  const s = useStore(code);
  const [wish, setWish] = useState("");
  const [lines] = useState(bench.selection);
  const path = activeTab(s)?.path ?? "";
  const close = () => {
    bench.set({ asking: null });
    bench.focusEditor();
  };
  const go = (text: string) => {
    if (text.trim() && !s.busy) void bench.change(text.trim());
  };
  const where = !lines ? fileName(path) : lines.from === lines.to ? `line ${lines.from}` : `lines ${lines.from}–${lines.to}`;
  return (
    <form
      className="change-bar"
      aria-label="Change with V.O.I.D."
      onSubmit={(e) => {
        e.preventDefault();
        go(wish);
      }}
    >
      {s.busy ? <LoaderCircle className="spin" size={16} aria-hidden /> : <Sparkles size={16} aria-hidden />}
      <input
        autoFocus
        value={wish}
        disabled={s.busy}
        maxLength={2_000}
        placeholder={s.busy ? "V.O.I.D. is writing the change…" : `What should change in ${where}?`}
        aria-label={`What should change in ${where}`}
        onChange={(e) => setWish(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== "Escape") return;
          e.stopPropagation();
          close();
        }}
      />
      {!wish && !s.busy && QUICK.map((q) => (
        <button key={q} type="button" className="chip" onClick={() => go(q)}>
          {q}
        </button>
      ))}
      <button type="submit" className="icon-btn" aria-label="Change it" title="Change it (Enter)" disabled={!wish.trim() || s.busy}>
        <ArrowUp size={16} aria-hidden />
      </button>
      <button type="button" className="icon-btn" aria-label="Close" title="Close (Esc)" onClick={close}>
        <X size={15} aria-hidden />
      </button>
    </form>
  );
}
