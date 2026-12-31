import type { ProjectRunRecord, ProjectSchedule } from "@void/contracts";
import type { Overview } from "./overview";
import { createIdStore } from "./store";

export const inboxRead = createIdStore("void.inbox.read.v1");
export const inboxCleared = createIdStore("void.inbox.cleared.v1");

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const KEPT_MS = 7 * 24 * 60 * 60 * 1000;

export type InboxKind = "approval" | "done" | "failed" | "planned" | "off" | "update";

export interface InboxItem {
  id: string;
  kind: InboxKind;
  title: string;
  text: string;
  at: string | null;
  /** Counts as unread until it is opened. */
  important: boolean;
  files: string[];
}

function clock(s: ProjectSchedule): string {
  return `${DAYS[s.weekday] ?? "Monday"} at ${String(s.hour).padStart(2, "0")}:${String(s.minute).padStart(2, "0")}`;
}

/** What needs the owner, what is finished, and what comes next, in that order. The bell stays for notifications. */
export function inboxItems(o: Overview, now: number, update?: { version: string; before: string } | null): InboxItem[] {
  const plans = new Map(o.projects.map((p) => [p.id, p]));
  const name = (id: string) => plans.get(id)?.name ?? "Task";
  const recent = (r: ProjectRunRecord) => r.ended_at != null && now - new Date(r.ended_at).getTime() < KEPT_MS;
  const items: InboxItem[] = [];
  for (const run of o.runs)
    if (run.status === "waiting_approval")
      items.push({
        id: `approval:${run.id}`,
        kind: "approval",
        title: `${name(run.project_id)} needs you`,
        text: "It waits for your decision on the Tasks page.",
        at: run.started_at ?? run.created_at,
        important: true,
        files: [],
      });
  if (update)
    items.push({
      id: `version:${update.version}`,
      kind: "update",
      title: "V.O.I.D. was updated",
      text: `Version ${update.version} is installed. Before, it was ${update.before}.`,
      at: null,
      important: true,
      files: [],
    });
  const ended = o.runs.filter(recent).sort((a, b) => (b.ended_at ?? "").localeCompare(a.ended_at ?? ""));
  for (const run of ended) {
    if (run.status !== "succeeded" && run.status !== "failed") continue;
    const files = run.artifacts ?? [];
    const good = run.status === "succeeded";
    items.push({
      id: `${good ? "done" : "failed"}:${run.id}`,
      kind: good ? "done" : "failed",
      title: `${name(run.project_id)} ${good ? "is finished" : "did not finish"}`,
      text: good ? (files.length ? "Open it here:" : "It saved no file.") : (run.error ?? "Open the task to see why."),
      at: run.ended_at ?? null,
      important: true,
      files,
    });
  }
  for (const s of [...o.schedules].sort((a, b) => a.next_run_at.localeCompare(b.next_run_at))) {
    const plan = plans.get(s.project_id);
    if (!plan || plan.status === "archived") continue;
    const on = s.enabled && plan.status === "active";
    items.push({
      id: on ? `schedule:${s.id}:${s.next_run_at}` : `schedule-off:${s.id}`,
      kind: on ? "planned" : "off",
      title: on ? plan.name : `${plan.name} is paused`,
      text: on ? `Runs next on ${clock(s)}.` : `Its weekly time, ${clock(s)}, is switched off.`,
      at: null,
      important: false,
      files: [],
    });
  }
  return items;
}

export function unreadCount(items: readonly InboxItem[], read: ReadonlySet<string>, cleared: ReadonlySet<string>): number {
  return items.filter((i) => i.important && !read.has(i.id) && !cleared.has(i.id)).length;
}
