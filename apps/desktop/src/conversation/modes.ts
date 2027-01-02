import { useEffect, useRef, useState } from "react";
import type { SendOptions } from "../../electron/bridge";
import { modelName } from "../models";

export type ModeId = "quick" | "balanced" | "deep";

export interface Mode extends Omit<SendOptions, "spoken"> {
  id: ModeId;
  label: string;
  hint: string;
  /** Deep only: this model looks things up; `model` writes the answer. */
  researchModel: string | null;
}

export function modeLabel(
  model: string | undefined,
  reasoning: boolean | undefined,
  deep?: boolean,
  make?: "picture" | "video",
): string | null {
  if (make) return make === "video" ? "Video" : "Picture";
  if (!model) return null;
  const name = modelName(model);
  if (deep) return `Deep · ${name}`;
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

/** What was chosen last time. Before the first choice it is "balanced", or "quick" on a PC without a graphics card. */
export function usualMode(quickFirst: boolean | undefined): ModeId {
  const saved = localStorage.getItem(MODE_KEY);
  if (saved === "quick" || saved === "balanced" || saved === "deep") return saved;
  return quickFirst ? "quick" : "balanced";
}

export function useMode(
  installed: readonly string[],
  defaultModel: string,
  quickFirst: boolean | undefined,
): [Mode, (id: ModeId) => void, readonly { id: ModeId; label: string }[], string, (model: string) => void, readonly string[]] {
  const models = ["auto", ...(installed.length > 0 ? installed : [defaultModel])];
  const [chosen, setChosen] = useState<ModeId | null>(null);
  const id = chosen ?? usualMode(quickFirst);
  const [picked, setPicked] = useState<string>(() => localStorage.getItem(MODEL_KEY) ?? "auto");
  const answer = models.includes(picked) ? picked : "auto";
  // Same model for Deep lookup + answer. A second 14B on a 16 GB card evicts the answer model
  // mid-chat (USB reload looks like "API dead" / no reply).
  const researchModel = id === "deep" ? answer : null;

  const hint =
    id === "quick"
      ? `Answers straight away (${modelName(answer)})`
      : id === "balanced"
        ? `Thinks, then answers (${modelName(answer)})`
        : `Looks it up, then answers (${modelName(answer)})`;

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
    setChosen(next);
  };
  const chooseModel = (next: string) => {
    if (!models.includes(next)) return;
    localStorage.setItem(MODEL_KEY, next);
    setPicked(next);
    // Background only: another model answers meanwhile. "auto" brings the usual one back.
    brought.current = next;
    void window.void.warmModel(next);
  };
  // A model picked last time is on its way before the first question, instead of the usual one.
  const brought = useRef("auto");
  useEffect(() => {
    if (answer === brought.current || installed.length === 0) return;
    brought.current = answer;
    void window.void.warmModel(answer);
  }, [answer, installed.length]);
  return [mode, choose, CHOICES, answer, chooseModel, models];
}
