import { useState } from "react";
import type { SendOptions } from "../../electron/bridge";

export type ModeId = "quick" | "balanced" | "deep";

export interface Mode extends Omit<SendOptions, "spoken"> {
  id: ModeId;
  label: string;
  hint: string;
}

/** Real model settings, not personas: each maps to a local model and whether it reasons before answering. */
export const MODES: readonly Mode[] = [
  { id: "quick", label: "Quick", model: "ollama/gemma4:12b", reasoning: false, hint: "Looks things up and answers straight away (Gemma 4)" },
  { id: "balanced", label: "Balanced", model: "ollama/gemma4:12b", reasoning: true, hint: "Looks things up, thinks, then answers (Gemma 4)" },
  { id: "deep", label: "Deep", model: "ollama/qwen3:14b", reasoning: true, hint: "A second opinion from another model, slower (qwen3 14b)" },
];

export function modeLabel(model: string | undefined, reasoning: boolean | undefined): string | null {
  if (!model) return null;
  const name = model.replace(/^ollama\//, "");
  // Messages from before modes existed did not record reasoning.
  const mode = reasoning === undefined ? undefined : MODES.find((m) => m.model === model && m.reasoning === reasoning);
  return mode ? `${mode.label} · ${name}` : name;
}

const KEY = "void.mode.v1";

export function useMode(allowed: readonly string[]): [Mode, (id: ModeId) => void, readonly Mode[]] {
  const [id, setId] = useState<string>(() => localStorage.getItem(KEY) ?? "balanced");
  const available = MODES.filter((m) => allowed.length === 0 || allowed.includes(m.model));
  const fallback = MODES[1] as Mode;
  const mode = available.find((m) => m.id === id) ?? available.find((m) => m.id === "balanced") ?? available[0] ?? fallback;
  const choose = (next: ModeId) => {
    localStorage.setItem(KEY, next);
    setId(next);
    const picked = available.find((m) => m.id === next) ?? available.find((m) => m.id === "balanced");
    if (picked) {
      void window.void.setBootModel(picked.model);
      void window.void.warmModel(picked.model);
    }
  };
  return [mode, choose, available];
}
