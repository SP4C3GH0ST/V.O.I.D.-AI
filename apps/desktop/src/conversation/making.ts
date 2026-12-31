import type { UsableModel } from "@void/contracts";
import { SHAPES, type MakeOptions, type Shape } from "../../electron/bridge";
import { createStore } from "../store";

export type MakeKind = MakeOptions["kind"];

/** "Picture" or "Video" is on beside the message box. Null: an ordinary chat. */
export const making = createStore<MakeOptions | null>(null);

const KEY = "void.making.v1";
const FRESH: Record<MakeKind, MakeOptions> = {
  picture: { kind: "picture", model: "", shape: "", seconds: 0, quick: false },
  video: { kind: "video", model: "", shape: "", seconds: 0, quick: false },
};

export const SHAPE_NAMES: Record<Shape, { name: string; hint: string; ratio: number | null }> = {
  "": { name: "Auto", hint: "The format that suits what you describe", ratio: null },
  square: { name: "Square", hint: "1:1", ratio: 1 },
  photo: { name: "Photo", hint: "3:2", ratio: 3 / 2 },
  wide: { name: "Wide", hint: "16:9", ratio: 16 / 9 },
  banner: { name: "Banner", hint: "21:9", ratio: 21 / 9 },
  portrait: { name: "Portrait", hint: "4:5", ratio: 4 / 5 },
  tall: { name: "Tall", hint: "9:16, for a phone", ratio: 9 / 16 },
  screen: { name: "Screen", hint: "The shape of your screen, for a wallpaper", ratio: 16 / 10 },
};
const VIDEO_SHAPES: readonly Shape[] = ["", "wide", "tall", "square", "photo", "portrait", "banner"];

export const shapesFor = (kind: MakeKind): readonly Shape[] => (kind === "video" ? VIDEO_SHAPES : SHAPES);

/** How long a video can be here. 0 leaves it to the description, or to five seconds. */
export function lengthsFor(model: UsableModel | undefined): readonly number[] {
  const longest = model?.longest_s || 5;
  return [0, 3, 5, 8, 10].filter((s) => s <= Math.max(5, longest));
}

function remembered(kind: MakeKind): MakeOptions {
  try {
    const all = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Record<MakeKind, Partial<MakeOptions>>>;
    const was = all[kind] ?? {};
    return {
      kind,
      model: typeof was.model === "string" ? was.model.slice(0, 64) : "",
      shape: shapesFor(kind).find((s) => s === was.shape) ?? "",
      seconds: typeof was.seconds === "number" && was.seconds >= 0 && was.seconds <= 10 ? was.seconds : 0,
      quick: was.quick === true,
    };
  } catch {
    return FRESH[kind];
  }
}

function remember(next: MakeOptions): void {
  try {
    const all = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Record<string, unknown>;
    localStorage.setItem(KEY, JSON.stringify({ ...all, [next.kind]: next }));
  } catch {
    // Without storage the settings last as long as the window.
  }
}

export function startMaking(kind: MakeKind, model?: string): void {
  const next = { ...remembered(kind), ...(model === undefined ? {} : { model }) };
  remember(next);
  making.set(next);
}

export function changeMaking(patch: Partial<Omit<MakeOptions, "kind">>): void {
  const now = making.get();
  if (!now) return;
  const next = { ...now, ...patch };
  remember(next);
  making.set(next);
}

export const stopMaking = (): void => making.set(null);

