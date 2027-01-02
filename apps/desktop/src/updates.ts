import type { UpdatesOut } from "@void/contracts";
import type { BridgeResult } from "../electron/bridge";
import { createStore } from "./store";

export type Choice = "now" | "close" | "later";

/** What is known about new versions. Null until the service has answered. */
export const updates = createStore<UpdatesOut | null>(null);
/** Why the last press of a button did not work. */
export const updateFault = createStore("");

const QUIET_MS = 30_000;
const BUSY_MS = 700;

let leaving = false;

function take(told: UpdatesOut): void {
  updates.set(told);
  // Chosen with "Update now": the program that swaps the versions starts when this window has closed.
  if (told.state === "ready" && told.when === "now") {
    if (!leaving) void window.void.quit();
    leaving = true;
  } else leaving = false;
}

async function ask(answer: Promise<BridgeResult<UpdatesOut>>): Promise<void> {
  updateFault.set("");
  const r = await answer;
  if (r.ok) take(r.value);
  else updateFault.set(r.error);
}

export const lookForUpdates = () => {
  updates.set((u) => (u ? { ...u, looking: true } : u));
  return ask(window.void.lookForUpdates()).finally(() => updates.set((u) => (u ? { ...u, looking: false } : u)));
};
export const chooseUpdate = (when: Choice) => ask(window.void.chooseUpdate(when));
export const lookDaily = (on: boolean) => {
  updates.set((u) => (u ? { ...u, look_daily: on } : u));
  return ask(window.void.lookForUpdatesDaily(on));
};
export const updateSeen = () => ask(window.void.updateSeen());
/** For when closing was called off, because a file was not saved. */
export const leaveAndUpdate = () => void window.void.quit();

/** Keeps the store fresh: often while something is being fetched, rarely otherwise. */
export function followUpdates(): () => void {
  let timer: ReturnType<typeof setTimeout>;
  let ended = false;
  const turn = async () => {
    const r = await window.void.updates();
    if (ended) return;
    if (r.ok && !updates.get()?.looking) take(r.value);
    timer = setTimeout(() => void turn(), updates.get()?.state === "fetching" ? BUSY_MS : QUIET_MS);
  };
  const again = updates.subscribe(() => {
    if (updates.get()?.state !== "fetching") return;
    clearTimeout(timer);
    timer = setTimeout(() => void turn(), BUSY_MS);
  });
  void turn();
  return () => {
    ended = true;
    again();
    clearTimeout(timer);
  };
}

export function percent(u: UpdatesOut): number | null {
  return u.size > 0 ? Math.min(100, Math.floor((u.done / u.size) * 100)) : null;
}

/** What the line under the top bar says, or null when there is nothing to say. */
export function updateNews(u: UpdatesOut | null): string | null {
  if (!u) return null;
  if (u.last?.ok) return `V.O.I.D. was updated to version ${u.last.version}.`;
  if (u.last) return `The update${u.last.version ? ` to version ${u.last.version}` : ""} did not work. ${u.last.message}`;
  if (u.problem) return u.problem;
  if (u.when === "now") {
    if (u.state === "ready") return `Version ${u.new_version} is ready. V.O.I.D. closes, updates itself and opens again.`;
    const far = percent(u);
    return `Fetching version ${u.new_version}${far === null ? "" : `, ${far} percent`}. Then V.O.I.D. closes, updates itself and opens again in a few minutes.`;
  }
  if (u.when === "close") return `Version ${u.new_version} is installed when you close V.O.I.D.`;
  return u.asks ? `Version ${u.new_version} of V.O.I.D. is here. You have ${u.version}.` : null;
}

/** "today at 14:05", "on 30 December" or "not yet". */
export function lookedAt(seconds: number, now = new Date()): string {
  if (!seconds) return "not yet";
  const at = new Date(seconds * 1000);
  const time = at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (at.toDateString() === now.toDateString()) return `today at ${time}`;
  return `on ${at.toLocaleDateString([], { day: "numeric", month: "long" })}`;
}
