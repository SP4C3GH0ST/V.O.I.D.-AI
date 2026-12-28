import { useEffect, useId, useRef, useState } from "react";

/** Custom model menu — native `<select>` uses the OS blue highlight; this stays on VOID yellow. */
export function ModelPick({
  models,
  value,
  onChange,
}: {
  models: readonly string[];
  value: string;
  onChange: (model: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const listId = useId();
  const label = value === "auto" ? "Auto" : value.replace(/^ollama\//, "");

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    addEventListener("mousedown", onDoc);
    addEventListener("keydown", onKey);
    return () => {
      removeEventListener("mousedown", onDoc);
      removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div className={`model-pick${open ? " open" : ""}`} ref={root}>
      <button
        type="button"
        className="model-pick-btn"
        aria-label="Model"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((v) => !v)}
      >
        {label}
      </button>
      {open && (
        <ul id={listId} className="model-pick-list" role="listbox" aria-label="Models">
          {models.map((m) => {
            const name = m === "auto" ? "Auto" : m.replace(/^ollama\//, "");
            const active = m === value;
            return (
              <li key={m} role="option" aria-selected={active}>
                <button
                  type="button"
                  className={active ? "model-option active" : "model-option"}
                  onClick={() => {
                    onChange(m);
                    setOpen(false);
                  }}
                >
                  {name}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
