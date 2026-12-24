import type { Approval, Health, Run, VoidEvent } from "@void/contracts";
import type { ConnectionState } from "../../electron/bridge";

/**
 * What the neural core and status UI show. Derived only from the API's event stream, run list and health;
 * the animation represents system state, never model "thinking".
 *
 * Spec priority: stopped > approval > error > speaking > executing > planning > listening > idle.
 * `disconnected` ranks above everything: without a live API connection nothing else is known.
 */
export type CoreStatus =
  | "disconnected"
  | "stopped"
  | "approval"
  | "error"
  | "speaking"
  | "executing"
  | "planning"
  | "listening"
  | "idle";

export type VoiceState = "idle" | "listening" | "speaking" | "muted";

export type ActiveRunStatus = "queued" | "running" | "streaming";

export interface ActiveRun {
  id: string;
  conversationId: string | null;
  status: ActiveRunStatus;
  since: string;
}

export interface CoreModel {
  runs: ReadonlyMap<string, ActiveRun>;
  lastSeq: number;
  stoppedAt: number | null;
  errorAt: number | null;
  errorDetail: string | null;
  pendingApprovals: ReadonlySet<string>;
  voice: VoiceState;
}

export interface CoreView {
  status: CoreStatus;
  runs: ActiveRun[];
  detail: string;
}

/** How long a stop or a failure stays visible before the core settles back. */
export const STOPPED_HOLD_MS = 6000;
export const ERROR_HOLD_MS = 8000;

export const EMPTY_MODEL: CoreModel = {
  runs: new Map(),
  lastSeq: 0,
  stoppedAt: null,
  errorAt: null,
  errorDetail: null,
  pendingApprovals: new Set(),
  voice: "idle",
};

const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);

/** Seed from `GET /v1/runs` so runs started before this window opened still appear. */
export function seedRuns(model: CoreModel, runs: readonly Run[]): CoreModel {
  const next = new Map(model.runs);
  for (const r of runs) {
    if (TERMINAL.has(r.status) || next.has(r.id)) continue;
    next.set(r.id, {
      id: r.id,
      conversationId: r.conversation_id,
      status: r.status === "running" ? "running" : "queued",
      since: r.started_at ?? r.created_at,
    });
  }
  return { ...model, runs: next };
}

export function applyEvents(model: CoreModel, events: readonly VoidEvent[]): CoreModel {
  let m = model;
  for (const e of [...events].sort((a, b) => a.seq - b.seq)) {
    if (e.seq <= m.lastSeq) continue;
    m = applyOne({ ...m, lastSeq: e.seq }, e);
  }
  return m;
}

function applyOne(m: CoreModel, e: VoidEvent): CoreModel {
  const p = e.payload as Record<string, unknown>;
  const at = Date.parse(e.timestamp);
  const runId = e.run_id ?? null;
  switch (e.type) {
    case "conversation.user_submitted": {
      if (!runId) return m;
      const runs = new Map(m.runs);
      runs.set(runId, { id: runId, conversationId: e.conversation_id ?? null, status: "queued", since: e.timestamp });
      return { ...m, runs, stoppedAt: null };
    }
    case "run.state.changed": {
      if (!runId) return m;
      const status = String(p.status);
      const runs = new Map(m.runs);
      if (TERMINAL.has(status)) {
        runs.delete(runId);
        if (status === "failed") {
          return { ...m, runs, errorAt: at, errorDetail: typeof p.error === "string" ? p.error : "run failed" };
        }
        return { ...m, runs };
      }
      const current = runs.get(runId);
      const next: ActiveRunStatus = status === "running" ? (current?.status === "streaming" ? "streaming" : "running") : "queued";
      runs.set(runId, {
        id: runId,
        conversationId: e.conversation_id ?? current?.conversationId ?? null,
        status: next,
        since: current?.since ?? e.timestamp,
      });
      return { ...m, runs };
    }
    case "model.stream.delta": {
      const current = runId ? m.runs.get(runId) : undefined;
      if (!current || current.status === "streaming") return m;
      const runs = new Map(m.runs);
      runs.set(current.id, { ...current, status: "streaming" });
      return { ...m, runs };
    }
    case "approval.requested": {
      const id = typeof p.approval_id === "string" ? p.approval_id : null;
      if (!id || m.pendingApprovals.has(id)) return m;
      const pending = new Set(m.pendingApprovals);
      pending.add(id);
      return { ...m, pendingApprovals: pending };
    }
    case "approval.decided": {
      const id = typeof p.approval_id === "string" ? p.approval_id : null;
      if (!id || !m.pendingApprovals.has(id)) return m;
      const pending = new Set(m.pendingApprovals);
      pending.delete(id);
      return { ...m, pendingApprovals: pending };
    }
    case "voice.state_changed": {
      const state = String(p.state);
      if (state !== "idle" && state !== "listening" && state !== "speaking" && state !== "muted") return m;
      return state === m.voice ? m : { ...m, voice: state };
    }
    case "system.degraded":
      return { ...m, errorAt: at, errorDetail: typeof p.detail === "string" ? p.detail : "runtime degraded" };
    case "system.stopped": {
      const cancelled = Array.isArray(p.cancelled_runs) ? p.cancelled_runs.map(String) : [];
      const runs = new Map(m.runs);
      for (const id of cancelled) runs.delete(id);
      return { ...m, runs, stoppedAt: at };
    }
    default:
      return m;
  }
}

export interface Inputs {
  connection: ConnectionState;
  apiReachable: boolean;
  health: Health | null;
}

export function deriveView(model: CoreModel, inputs: Inputs, now: number): CoreView {
  const runs = [...model.runs.values()].sort((a, b) => a.since.localeCompare(b.since));
  if (!inputs.apiReachable || inputs.connection !== "connected") {
    const detail = !inputs.apiReachable ? "VOID API is not reachable" : `event stream ${inputs.connection}`;
    return { status: "disconnected", runs, detail };
  }
  if (model.stoppedAt !== null && now - model.stoppedAt < STOPPED_HOLD_MS) {
    return { status: "stopped", runs, detail: "Stopped by owner" };
  }
  const unhealthy = inputs.health?.components.find((c) => c.status !== "ok" && c.status !== "disabled");
  if (unhealthy) {
    return { status: "error", runs, detail: `${unhealthy.name}: ${unhealthy.detail ?? unhealthy.status}` };
  }
  if (model.errorAt !== null && now - model.errorAt < ERROR_HOLD_MS) {
    return { status: "error", runs, detail: model.errorDetail ?? "error" };
  }
  if (model.pendingApprovals.size > 0) {
    return { status: "approval", runs, detail: countText(model.pendingApprovals.size, "approval needed", "approvals needed") };
  }
  if (model.voice === "speaking") return { status: "speaking", runs, detail: "Speaking" };
  const executing = runs.filter((r) => r.status !== "queued").length;
  if (executing > 0) return { status: "executing", runs, detail: countText(executing, "run executing", "runs executing") };
  if (runs.length > 0) return { status: "planning", runs, detail: countText(runs.length, "run queued", "runs queued") };
  if (model.voice === "listening") return { status: "listening", runs, detail: "Listening" };
  return { status: "idle", runs, detail: "Ready" };
}

function countText(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

export const STATUS_LABEL: Record<CoreStatus, string> = {
  disconnected: "Disconnected",
  stopped: "Stopped",
  approval: "Approval",
  speaking: "Speaking",
  listening: "Listening",
  error: "Attention",
  executing: "Executing",
  planning: "Queued",
  idle: "Idle",
};

/** Approvals still awaiting a decision, seeded after (re)connect so a missed event cannot hide one. */
export function seedApprovals(model: CoreModel, approvals: readonly Approval[]): CoreModel {
  const pending = new Set(approvals.flatMap((a) => (a.status === "pending" && a.id ? [a.id] : [])));
  return { ...model, pendingApprovals: pending };
}

/** Voice state reported by the API on (re)connect, for windows that missed the transition events. */
export function seedVoice(model: CoreModel, voice: string): CoreModel {
  if (voice !== "idle" && voice !== "listening" && voice !== "speaking" && voice !== "muted") return model;
  return voice === model.voice ? model : { ...model, voice };
}
