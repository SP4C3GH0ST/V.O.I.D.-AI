import type { ProjectPlan, VoidEvent } from "@void/contracts";
import { CalendarClock, Check, Circle, ListChecks, LoaderCircle, Play, RotateCw, Square, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { TaskRef } from "../chat";
import { overview, reloadOverview } from "../overview";
import { useStore } from "../store";
import { FileChip } from "./FileChip";

const LIVE = new Set(["queued", "running", "waiting_approval"]);
export const WORDS: Record<string, string> = {
  queued: "Starting",
  running: "Running",
  waiting_approval: "Waiting for you",
  succeeded: "Done",
  failed: "Did not finish",
  cancelled: "Stopped",
};

export function whenText(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
}

/** Which node of which run does what right now, from the `project.step` events. */
export function stepLine(e: VoidEvent): { run: string; node: string; line: string } | null {
  if (e.type !== "project.step") return null;
  const p = e.payload as Record<string, unknown>;
  const words = p.state === "running" ? [p.label, p.target] : [p.summary];
  const line = words.filter((x): x is string => typeof x === "string" && x !== "").join(": ");
  return line ? { run: String(p.project_run_id), node: String(p.node_id), line } : null;
}

/** The steps of a run in the order of the plan; the record of a run keeps them by name. */
export function inOrder<T extends { node_id: string }>(steps: readonly T[], plan: ProjectPlan | null | undefined): T[] {
  const place = new Map(plan?.nodes.map((n, i) => [n.id, i]));
  return [...steps].sort((a, b) => (place.get(a.node_id) ?? 999) - (place.get(b.node_id) ?? 999));
}

/** The steps of one run, each with its state; the running one says what it is doing. */
export function TaskSteps({
  steps,
  doing = {},
}: {
  steps: readonly { node_id: string; title: string; status: string }[];
  doing?: Readonly<Record<string, string>>;
}) {
  return (
    <ol className="task-live-steps">
      {steps.map((n) => {
        const now = n.status === "running" || n.status === "waiting_approval";
        const Icon = n.status === "succeeded" ? Check : n.status === "failed" ? TriangleAlert : now ? LoaderCircle : Circle;
        return (
          <li key={n.node_id} className={n.status}>
            <Icon size={13} className={n.status === "running" ? "spin" : undefined} aria-hidden />
            <span>
              {n.title}
              {n.status === "running" && doing[n.node_id] && <em>{doing[n.node_id]}</em>}
            </span>
            <span className="sr-only">{WORDS[n.status] ?? n.status}</span>
          </li>
        );
      })}
    </ol>
  );
}

interface Props {
  task: TaskRef;
  subscribe: (fn: (e: VoidEvent) => void) => () => void;
  onOpenTasks: () => void;
}

/** A task that was set up in this chat: every step as it happens, its files, and one button to stop or repeat it. */
export function TaskCard({ task, subscribe, onOpenTasks }: Props) {
  const all = useStore(overview);
  const plan = all.projects.find((p) => p.id === task.projectId) ?? null;
  const run = all.runs
    .filter((r) => r.project_id === task.projectId)
    .reduce<(typeof all.runs)[number] | null>((best, r) => (!best || r.created_at > best.created_at ? r : best), null);
  const next =
    all.schedules.filter((s) => s.project_id === task.projectId && s.enabled).sort((a, b) => a.next_run_at.localeCompare(b.next_run_at))[0] ?? null;
  const gone = all.loaded && (!plan || plan.status === "archived");
  const [doing, setDoing] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const shownRun = useRef<string | null>(null);
  shownRun.current = run?.id ?? null;

  useEffect(
    () =>
      subscribe((e) => {
        const step = stepLine(e);
        if (step && step.run === shownRun.current) setDoing((d) => ({ ...d, [step.node]: step.line }));
      }),
    [subscribe],
  );

  const act = async (what: () => Promise<{ ok: true } | { ok: false; error: string }>) => {
    setBusy(true);
    setError(null);
    const r = await what();
    if (!r.ok) setError(r.error);
    await reloadOverview();
    setBusy(false);
  };

  const live = run !== null && LIVE.has(run.status);
  const steps = (run && inOrder(run.node_states, plan)) ?? plan?.nodes.map((n) => ({ node_id: n.id, title: n.title, status: "pending", error: null })) ?? [];
  const done = steps.filter((n) => n.status === "succeeded").length;
  const state = gone ? "Removed" : run ? (WORDS[run.status] ?? run.status) : next ? "Scheduled" : "Ready";
  const Head = live ? LoaderCircle : run?.status === "succeeded" ? Check : run?.status === "failed" ? TriangleAlert : next ? CalendarClock : ListChecks;

  return (
    <section className={`task-live ${run?.status ?? "none"}`} aria-label={`Task ${plan?.name ?? task.name}`}>
      <header>
        <Head size={15} className={live ? "spin" : undefined} aria-hidden />
        <strong>{plan?.name ?? task.name}</strong>
        <span className="task-live-state" role="status">
          {state}
          {live && steps.length > 0 && ` · ${Math.min(done + 1, steps.length)} of ${steps.length}`}
        </span>
      </header>
      {!gone && steps.length > 0 && <TaskSteps steps={steps} doing={doing} />}
      {run?.error && !live && <p className="notice-inline">{run.error}</p>}
      {!live && (run?.artifacts ?? []).map((path) => <FileChip key={path} path={path} />)}
      {next && !live && <p className="muted task-live-next">Next: {whenText(next.next_run_at)}</p>}
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
      {!gone && (
        <footer>
          {live ? (
            <button type="button" className="ghost small" disabled={busy} onClick={() => void act(() => window.void.cancelProjectRun(run.id))}>
              <Square size={11} fill="currentColor" aria-hidden /> Stop
            </button>
          ) : (
            plan?.status === "active" && (
              <button type="button" className="ghost small" disabled={busy} onClick={() => void act(() => window.void.startProjectRun(task.projectId))}>
                {run ? <RotateCw size={12} aria-hidden /> : <Play size={12} aria-hidden />} {run ? "Run again" : "Run now"}
              </button>
            )
          )}
          <button type="button" className="ghost small" onClick={onOpenTasks}>
            Open tasks
          </button>
        </footer>
      )}
    </section>
  );
}
