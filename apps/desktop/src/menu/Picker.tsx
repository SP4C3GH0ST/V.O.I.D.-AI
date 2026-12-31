import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { fits } from "./items";

export interface Choice {
  id: string;
  label: string;
  hint?: string;
  mark?: ReactNode;
  run: () => void;
}

const MOST = 60;

/** Type a few letters, choose with the arrows, Enter. For files and for commands. */
export function Picker({ label, placeholder, choices, empty, onClose }: {
  label: string;
  placeholder: string;
  choices: readonly Choice[];
  empty: string;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(0);
  const list = useRef<HTMLUListElement>(null);
  const before = useRef(document.activeElement);
  const found = useMemo(() => {
    if (!query.trim()) return choices.slice(0, MOST);
    return choices
      .map((c) => ({ c, score: Math.max(fits(query, c.label) * 1.2, fits(query, `${c.hint ?? ""} ${c.label}`)) }))
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, MOST)
      .map((x) => x.c);
  }, [choices, query]);
  useEffect(() => setAt(0), [query]);
  useEffect(() => {
    list.current?.children[at]?.scrollIntoView({ block: "nearest" });
  }, [at]);
  const back = () => {
    onClose();
    if (before.current instanceof HTMLElement) before.current.focus();
  };
  const take = (choice: Choice | undefined) => {
    if (!choice) return;
    back();
    choice.run();
  };
  return createPortal(
    <div className="picker-back" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="picker" role="dialog" aria-label={label}>
        <input
          autoFocus
          value={query}
          placeholder={placeholder}
          aria-label={placeholder}
          spellCheck={false}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") back();
            else if (e.key === "Enter") take(found[at]);
            else if (e.key === "ArrowDown") setAt((n) => (n + 1) % Math.max(1, found.length));
            else if (e.key === "ArrowUp") setAt((n) => (n - 1 + found.length) % Math.max(1, found.length));
            else return;
            e.preventDefault();
            e.stopPropagation();
          }}
        />
        {found.length > 0 ? (
          <ul ref={list} role="listbox" aria-label={label}>
            {found.map((c, i) => (
              <li key={c.id} role="option" aria-selected={i === at} className={i === at ? "lit" : undefined} onPointerMove={() => setAt(i)} onClick={() => take(c)}>
                {c.mark}
                <span className="picker-label">{c.label}</span>
                {c.hint && <span className="picker-hint">{c.hint}</span>}
              </li>
            ))}
          </ul>
        ) : (
          <p className="picker-empty">{empty}</p>
        )}
      </div>
    </div>,
    document.body,
  );
}
