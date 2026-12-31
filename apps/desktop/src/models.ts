import type { Capabilities, UsableModel } from "@void/contracts";
import { createStore } from "./store";

/** The models this PC can use, as the API names them. */
export const models = createStore<readonly UsableModel[]>([]);

const plain = (id: string) => id.replace(/^ollama\//, "");

/** `hf.co/maker/Some-Model-GGUF:Q4_K_M` without the address, for a model the API has not named yet. */
function short(id: string): string {
  const [path = "", tag] = plain(id).split(":");
  if (!path.includes("/")) return plain(id);
  const base = path.slice(path.lastIndexOf("/") + 1).replace(/[-_]?gguf$/i, "");
  return tag && tag !== "latest" ? `${base} (${tag})` : base;
}

/** What the owner reads for a model, never its address. */
export function modelName(id: string, known: readonly UsableModel[] = models.get()): string {
  if (plain(id) === "auto") return "Auto";
  return known.find((m) => plain(m.id) === plain(id))?.name ?? short(id);
}

/** The list under the message box. An API that does not describe its models yet still names them. */
export function usable(caps: Capabilities | null): readonly UsableModel[] {
  if (!caps) return [];
  if (caps.models?.length) return caps.models;
  return caps.allowed_models.map((id) => ({
    id, name: short(id), kind: "talk", about: "", ready: true, usual: id === caps.default_model, heavy: false, size: 0, longest_s: 0,
  }));
}

/** The model for pictures or videos: the one that was picked, else the one V.O.I.D. takes. */
export function makerOf(kind: "picture" | "video", picked: string, known: readonly UsableModel[]): UsableModel | undefined {
  const able = known.filter((m) => m.kind === kind);
  return able.find((m) => m.id === picked) ?? able.find((m) => m.usual) ?? able[0];
}
