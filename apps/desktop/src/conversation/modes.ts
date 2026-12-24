import { useState } from "react";
import type { SendOptions } from "../../electron/bridge";

export type ModeId = "quick" | "balanced" | "deep";

export interface Mode extends Omit<SendOptions, "spoken"> {
  id: ModeId;
  label: string;
  hint: string;
  /** Deep only: this model looks things up; `model` writes the answer. */
  researchModel: string | null;
}

function short(model: string): string {
  return model.replace(/^ollama\//, "");
}

export function modeLabel(model: string | undefined, reasoning: boolean | undefined): string | null {
  if (!model) return null;
  const name = short(model);
  if (reasoning === false) return `Quick · ${name}`;
  if (reasoning === true) return `Balanced · ${name}`;
  return name;
}

const MODE_KEY = "void.mode.v1";
const MODEL_KEY = "void.model.v1";

const CHOICES: readonly { id: ModeId; label: string }[] = [
  { id: "quick", label: "Quick" },
  { id: "balanced", label: "Balanced" },
  { id: "deep", label: "Deep" },
];

export function useMode(
  installed: readonly string[],
  defaultModel: string,
): [Mode, (id: ModeId) => void, readonly { id: ModeId; label: string }[], string, (model: string) => void, readonly string[]] {
  const models = installed.length > 0 ? [...installed] : [defaultModel];
  const [id, setId] = useState<ModeId>(() => {
    const saved = localStorage.getItem(MODE_KEY);
    return saved === "quick" || saved === "balanced" || saved === "deep" ? saved : "balanced";
  });
  const [picked, setPicked] = useState<string>(() => localStorage.getItem(MODEL_KEY) ?? defaultModel);
  const answer = models.includes(picked) ? picked : models.includes(defaultModel) ? defaultModel : models[0]!;
  const other = models.find((m) => m !== answer) ?? null;
  const research = id === "deep" ? (answer === defaultModel ? other : defaultModel) : null;
  const researchModel = research && research !== answer ? research : null;

  const hint =
    id === "quick"
      ? `Answers straight away (${short(answer)})`
      : id === "balanced"
        ? `Thinks, then answers (${short(answer)})`
        : researchModel
          ? `Looks it up with ${short(researchModel)}, then answers with ${short(answer)}`
          : `Thinks, then answers (${short(answer)})`;

  const mode: Mode = {
    id,
    label: id === "quick" ? "Quick" : id === "balanced" ? "Balanced" : "Deep",
    model: answer,
    reasoning: id !== "quick",
    researchModel,
    hint,
  };

  const choose = (next: ModeId) => {
    localStorage.setItem(MODE_KEY, next);
    setId(next);
  };
  const chooseModel = (next: string) => {
    if (!models.includes(next)) return;
    localStorage.setItem(MODEL_KEY, next);
    setPicked(next);
    // Background only. Never blocks the loading screen, and never becomes the boot model.
    void window.void.warmModel(next);
  };
  return [mode, choose, CHOICES, answer, chooseModel, models];
}
