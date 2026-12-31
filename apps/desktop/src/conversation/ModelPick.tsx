import type { UsableModel } from "@void/contracts";
import { useEffect, useId, useRef, useState } from "react";
import type { MakeOptions } from "../../electron/bridge";
import { makerOf, modelName } from "../models";
import type { MakeKind } from "./making";

const GROUPS: readonly { kind: UsableModel["kind"]; title: string }[] = [
  { kind: "talk", title: "Chat, documents and code" },
  { kind: "picture", title: "Pictures" },
  { kind: "video", title: "Videos" },
];

function note(m: UsableModel): string {
  if (!m.ready) return `${m.about}. Has to be fetched first, ${(m.size / 1e9).toFixed(0)} GB`;
  if (m.heavy) return `${m.about ? `${m.about}. ` : ""}Larger than the graphics card, so it takes longer`;
  return m.about;
}

/** Custom model menu — native `<select>` uses the OS blue highlight; this stays on VOID yellow. */
export function ModelPick({
  models,
  value,
  onChange,
  make,
  onMake,
}: {
  models: readonly UsableModel[];
  value: string;
  onChange: (model: string) => void;
  /** A picture or video is being described: then the button names the model for that. */
  make: MakeOptions | null;
  /** Absent where nothing is painted, as beside the code. */
  onMake?: ((kind: MakeKind, model: string) => void) | undefined;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const listId = useId();
  const maker = make ? makerOf(make.kind, make.model, models) : undefined;
  const label = maker?.name ?? modelName(value, models);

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

  const option = (key: string, name: string, about: string, active: boolean, choose: () => void) => (
    <li key={key} role="option" aria-selected={active}>
      <button
        type="button"
        className={active ? "model-option active" : "model-option"}
        onClick={() => {
          choose();
          setOpen(false);
        }}
      >
        <span>{name}</span>
        {about && <small>{about}</small>}
      </button>
    </li>
  );

  return (
    <div className={`model-pick${open ? " open" : ""}`} ref={root}>
      <button
        type="button"
        className="model-pick-btn"
        aria-label="Model"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        title={label}
        onClick={() => setOpen((v) => !v)}
      >
        {label}
      </button>
      {open && (
        <div id={listId} className="model-pick-list" role="listbox" aria-label="Models">
          {GROUPS.map(({ kind, title }) => {
            const able = models.filter((m) => m.kind === kind);
            if (kind !== "talk" && (able.length === 0 || !onMake)) return null;
            return (
              <ul key={kind} role="group" aria-label={title}>
                <li className="model-group" role="presentation">
                  {title}
                </li>
                {kind === "talk" && option("auto", "Auto", "V.O.I.D. takes the right one for what you ask", !make && value === "auto", () => onChange("auto"))}
                {able.map((m) =>
                  option(
                    m.id,
                    m.name,
                    note(m),
                    make ? m.id === maker?.id : m.id === value,
                    kind === "talk" ? () => onChange(m.id) : () => onMake?.(kind, m.id),
                  ),
                )}
              </ul>
            );
          })}
        </div>
      )}
    </div>
  );
}
