import type { Health, VoidEvent } from "@void/contracts";
import type { ConnectionState } from "../../electron/bridge";
import type { ActiveRun } from "./state";

/**
 * What the brain shows: V.O.I.D.'s real parts as regions, and the paths data takes between them. Pulses come
 * from events in the API's stream and from runs that are active now. Nothing here is random or decorative, and
 * none of it depicts what happens inside the language model.
 */
export type HubId = "chat" | "api" | "database" | "gateway" | "model" | "events";

export interface Hub {
  id: HubId;
  label: string;
  about: string;
  at: readonly [number, number, number];
}

export const HUBS: readonly Hub[] = [
  { id: "chat", label: "Chat", about: "Messages you send and replies shown here.", at: [-0.16, 0.12, -0.78] },
  { id: "api", label: "API", about: "V.O.I.D.'s local service. Every request passes its permission check.", at: [0.02, -0.5, -0.24] },
  { id: "database", label: "Database", about: "Postgres on this PC: chats, runs and the audit log.", at: [0.26, -0.3, 0.42] },
  { id: "gateway", label: "Assistant", about: "Decides with the model which tools to use, and runs them.", at: [-0.04, 0.08, 0.1] },
  { id: "model", label: "Model", about: "The local language model in Ollama.", at: [0.14, 0.3, 0.72] },
  { id: "events", label: "Live events", about: "The stream that carries progress back to this window.", at: [-0.12, 0.56, -0.22] },
];

export const ROUTES = [
  ["chat", "api"],
  ["api", "database"],
  ["api", "gateway"],
  ["gateway", "model"],
  ["api", "events"],
  ["events", "chat"],
] as const satisfies readonly (readonly [HubId, HubId])[];

export interface Signal {
  route: number;
  reverse: boolean;
  /** Position in a chain: hop 1 starts when hop 0 arrives. */
  hop: number;
  runId: string | null;
}

export const hubIndex = (id: HubId): number => HUBS.findIndex((h) => h.id === id);

function path(runId: string | null, ...stops: HubId[]): Signal[] {
  return stops.slice(1).map((to, hop) => {
    const from = stops[hop];
    const forward = ROUTES.findIndex(([a, b]) => a === from && b === to);
    const route = forward >= 0 ? forward : ROUTES.findIndex(([a, b]) => a === to && b === from);
    if (route < 0) throw new Error(`no route ${from} -> ${to}`);
    return { route, reverse: forward < 0, hop, runId };
  });
}

/** The route each event has just travelled. With the test fixture there is no model, so none is shown working. */
export function signalsFor(e: VoidEvent, fixture: boolean): Signal[] {
  const run = e.run_id ?? null;
  switch (e.type) {
    case "conversation.user_submitted":
      return path(run, "chat", "api", "database");
    case "run.state.changed": {
      const status = String((e.payload as Record<string, unknown>).status);
      if (status === "queued") return path(run, "api", "database");
      if (status === "running") return path(run, "api", "gateway");
      return path(run, "gateway", "api", "events", "chat");
    }
    case "model.stream.delta":
      return fixture ? path(run, "gateway", "api", "events", "chat") : path(run, "model", "gateway", "api", "events", "chat");
    case "model.stream.completed":
      return path(run, "api", "database");
    case "system.degraded":
      return path(run, "gateway", "api", "events");
    case "approval.requested":
      return path(run, "chat", "api");
    case "approval.decided":
      return path(run, "api", "events", "chat");
    case "tool.started":
      return path(run, "gateway", "api");
    case "tool.executed":
      return path(run, "api", "database");
    case "tool.denied":
      return path(run, "api", "events");
    case "voice.state_changed": {
      const state = String((e.payload as Record<string, unknown>).state);
      if (state === "listening") return path(run, "chat", "api");
      if (state === "speaking") return path(run, "api", "events", "chat");
      return [];
    }
    case "system.stopped":
      return path(run, "chat", "api", "gateway");
    default:
      return [];
  }
}

/** The step a run is on right now, repeated while it lasts, so a long wait for the model is visible. */
export function ongoing(run: ActiveRun, fixture: boolean): Signal[] {
  if (run.status === "queued") return path(run.id, "api", "database");
  return fixture ? path(run.id, "api", "gateway") : path(run.id, "gateway", "model");
}

export type HubLevel = "ok" | "working" | "down" | "unknown";

export interface HubState {
  level: HubLevel;
  detail: string;
}

export interface HubInputs {
  connection: ConnectionState;
  apiError: string | null;
  health: Health | null;
  runs: readonly ActiveRun[];
  fixture: boolean;
  /** Reply updates received per second, measured in this window. */
  rate: number;
}

export function hubStates(i: HubInputs): Record<HubId, HubState> {
  const apiUp = i.apiError === null && i.health !== null;
  const executing = i.runs.filter((r) => r.status !== "queued").length;
  const streaming = i.runs.some((r) => r.status === "streaming");
  const component = (name: string): HubState => {
    const c = apiUp ? i.health?.components.find((x) => x.name === name) : undefined;
    if (!c) return { level: "unknown", detail: "unknown" };
    return c.status === "ok" ? { level: "ok", detail: "ready" } : { level: "down", detail: c.status };
  };
  const gateway = component("runtime");
  const busy = (base: HubState, on: boolean, detail: string): HubState => (base.level === "ok" && on ? { level: "working", detail } : base);
  const connected = i.connection === "connected";
  const api: HubState = i.apiError ? { level: "down", detail: "not reachable" } : apiUp ? { level: "ok", detail: "ready" } : { level: "unknown", detail: "checking" };
  const model: HubState = i.fixture
    ? { level: "unknown", detail: "none (test fixture)" }
    : gateway.level !== "ok"
      ? { level: "unknown", detail: "unknown" }
      : executing === 0
        ? { level: "ok", detail: "waiting" }
        : { level: "working", detail: streaming ? "writing" : "loading or thinking" };
  return {
    chat: busy({ level: "ok", detail: "ready" }, i.runs.length > 0, `${i.runs.length} awaiting reply`),
    api: busy(api, i.runs.length > 0, `${i.runs.length} run${i.runs.length === 1 ? "" : "s"}`),
    database: component("database"),
    gateway: busy(gateway, executing > 0, `running ${executing}`),
    model,
    events: busy(connected ? { level: "ok", detail: "connected" } : { level: "down", detail: i.connection }, i.rate > 0, `${i.rate.toFixed(0)} updates/s`),
  };
}

export function elapsed(since: string, now: number): string {
  const s = Math.max(0, Math.floor((now - Date.parse(since)) / 1000));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}
