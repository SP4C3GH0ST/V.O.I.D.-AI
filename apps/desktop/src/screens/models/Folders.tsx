import { useEffect, useState } from "react";
import type { PersonalModelsOut } from "../../../electron/bridge";

const NAMES: Record<string, string> = {
  ollama: "Language models",
  whisper: "Listening",
  kokoro: "Speaking",
  speaker: "Knowing voices",
  image: "Pictures",
  video: "Videos",
};

/** Where V.O.I.D. looks for each kind of model. */
export function Folders() {
  const [models, setModels] = useState<PersonalModelsOut | null>(null);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => void window.void.personalModels().then((r) => (r.ok ? setModels(r.value) : setNote(r.error))), []);
  if (!models) return <p className="muted">{note ?? "Looking for the folders\u2026"}</p>;

  const save = async (folders: Record<string, string>, said: string) => {
    const saved = await window.void.savePersonalModels(folders);
    if (saved.ok) setModels(saved.value);
    setNote(saved.ok ? said : saved.error);
  };
  return (
    <div className="folder-grid">
      {models.folders.map((row) => (
        <div key={row.kind} className="folder-field">
          <span className="hud-label">{NAMES[row.kind] ?? row.kind}</span>
          <span className="hint">{row.hint}</span>
          <input className="hud-input" aria-label={`${row.kind} folder`} readOnly value={row.path || "not set"} title={row.path || undefined} />
          <button
            type="button"
            className="hud-btn"
            aria-label={`Browse for the ${row.kind} folder`}
            onClick={() =>
              void window.void.pickFolder().then((picked) => {
                if (picked.ok && picked.value) return save({ [row.kind]: picked.value }, "Saved. Restart VOID so speech and voice load from the new folder.");
              })
            }
          >
            Browse
          </button>
        </div>
      ))}
      <button
        type="button"
        className="hud-btn"
        onClick={() =>
          void window.void.searchPersonalModels().then((found) => {
            if (!found.ok) return setNote(found.error);
            const suggested = Object.fromEntries(Object.entries(found.value.suggested ?? {}).filter(([, path]) => Boolean(path)));
            void save(suggested, "Search filled the folders it could confirm. Restart VOID if a path changed.");
          })
        }
      >
        Search this PC
      </button>
      {note && <p className="hint">{note}</p>}
    </div>
  );
}
