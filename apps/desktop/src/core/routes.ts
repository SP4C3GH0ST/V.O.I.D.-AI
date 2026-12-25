import type { Health, VoidEvent } from "@void/contracts";
import type { ConnectionState } from "../../electron/bridge";
import type { ActiveRun } from "./state";

/**
 * What the brain shows: V.O.I.D.'s real parts as regions, and the paths data takes between them. Pulses come
 * from events in the API's stream and from runs that are active now. Nothing here is random or decorative, and
 * none of it depicts what happens inside the language model.
 */
export type HubId =
  | "chat"
  | "api"
  | "database"
  | "gateway"
  | "model"
  | "events"
  | "voice"
  | "tools"
  | "memory"
  | "agents"
  | "workspace"
  | "security"
  | "projects"
  | "speech"
  | "runtime"
  | "ledger";

export interface Hub {
  id: HubId;
  label: string;
  /** One-line summary on the systems list. */
  about: string;
  /** Full hover-card body. */
  brief: string;
  /** What this node talks to. */
  links: string;
  at: readonly [number, number, number];
}

export const HUBS: readonly Hub[] = [
  {
    id: "chat",
    label: "Chat",
    about: "Owner messages and replies in this window.",
    brief: "The desktop conversation surface. User turns enter here; streamed replies and system notices leave through Live events.",
    links: "API · Voice · Security",
    at: [-0.18, 0.14, -0.82],
  },
  {
    id: "api",
    label: "API",
    about: "Local VOID service. Every request is permission-checked.",
    brief: "FastAPI on this PC. Auth, tool policy, run lifecycle, and fan-out to database, gateway, events, and workspace.",
    links: "Database · Gateway · Events · Tools · Memory",
    at: [0.02, -0.52, -0.22],
  },
  {
    id: "database",
    label: "Database",
    about: "Postgres: chats, runs, audit, speech lexicon.",
    brief: "Local PostgreSQL with pgvector. Stores conversations, agent/project state, memories, and learned speech corrections.",
    links: "API · Memory",
    at: [0.32, -0.34, 0.38],
  },
  {
    id: "gateway",
    label: "Assistant",
    about: "Plans with the model and runs tools.",
    brief: "Runtime assistant loop: builds prompts, chooses tools, tracks steps/budget, and routes work to Model, Agents, and Tools.",
    links: "Model · Tools · Agents · API",
    at: [-0.06, 0.06, 0.08],
  },
  {
    id: "model",
    label: "Model",
    about: "Local language model via Ollama.",
    brief: "On-device LLM inference. Streaming tokens return through Assistant → API → Live events → Chat.",
    links: "Assistant",
    at: [0.18, 0.34, 0.74],
  },
  {
    id: "events",
    label: "Live events",
    about: "SSE stream of progress into this window.",
    brief: "Server-sent event bus. Powers brain pulses, run chips, approvals, and voice state without polling.",
    links: "API · Chat",
    at: [-0.14, 0.58, -0.18],
  },
  {
    id: "voice",
    label: "Voice",
    about: "Listen / speak: ASR, TTS, barge-in.",
    brief: "Microphone capture, local speech recognition, echo control, and speech synthesis. Lexicon corrections improve future hearings.",
    links: "Chat · API · Events",
    at: [-0.42, 0.02, -0.48],
  },
  {
    id: "tools",
    label: "Tools",
    about: "Web, files, notes, screenshots, PC control.",
    brief: "Allowlisted tools the assistant may call. Each call is logged; denied tools never leave the API gate.",
    links: "Assistant · API · Workspace",
    at: [0.38, 0.08, -0.12],
  },
  {
    id: "memory",
    label: "Memory",
    about: "Facts, preferences, routines (pgvector).",
    brief: "Canonical memories and speech lexicon. Semantic recall feeds Jarvis-style routines and corrections across chats.",
    links: "Database · API · Assistant",
    at: [0.48, -0.08, 0.22],
  },
  {
    id: "agents",
    label: "Agents",
    about: "Approved specialists with fixed budgets.",
    brief: "Draft → activate lifecycle for scoped agents. Runs are capped by tools, time, steps, children, and cost.",
    links: "Assistant · API · Memory",
    at: [-0.36, 0.28, 0.28],
  },
  {
    id: "workspace",
    label: "Workspace",
    about: "Artifacts: docs, sheets, notes, shots.",
    brief: "Files VOID creates or opens for you. Surfaced in the artifact rail and tied to project/tool effects.",
    links: "Tools · API · Projects",
    at: [0.22, -0.58, 0.12],
  },
  {
    id: "security",
    label: "Security",
    about: "Approvals, allowlists, chat permissions.",
    brief: "Permission checks and owner approvals. Blocks secrets in memory, unknown tools, and unbounded agent budgets.",
    links: "Chat · API · Tools",
    at: [-0.28, -0.28, -0.42],
  },
  {
    id: "projects",
    label: "Projects",
    about: "Durable DAGs, schedules, checkpoints.",
    brief: "Background workflows with leases, approval interrupts, and an effect ledger so steps never double-send.",
    links: "API · Workspace · Agents",
    at: [0.42, -0.42, -0.28],
  },
  {
    id: "speech",
    label: "Speech",
    about: "Lexicon corrections and ASR repair.",
    brief: "Learned heard→meant pairs in Postgres. Auto-applies on later transcripts; taught by correct_speech.",
    links: "Voice · Memory · Database",
    at: [-0.52, 0.22, -0.2],
  },
  {
    id: "runtime",
    label: "Runtime",
    about: "Local worker health and model host.",
    brief: "Ollama reachability, run workers, and degraded/stopped signals that light the brain status.",
    links: "Model · API · Events",
    at: [0.08, 0.52, 0.42],
  },
  {
    id: "ledger",
    label: "Ledger",
    about: "Audit trail of tools and effects.",
    brief: "Immutable log of tool calls, approvals, and project effects — what actually ran on this PC.",
    links: "API · Database · Security",
    at: [0.52, 0.18, 0.48],
  },
];

export const ROUTES = [
  ["chat", "api"],
  ["api", "database"],
  ["api", "gateway"],
  ["gateway", "model"],
  ["api", "events"],
  ["events", "chat"],
  ["chat", "voice"],
  ["voice", "api"],
  ["api", "voice"],
  ["voice", "events"],
  ["gateway", "tools"],
  ["tools", "api"],
  ["api", "memory"],
  ["memory", "database"],
  ["gateway", "agents"],
  ["agents", "api"],
  ["tools", "workspace"],
  ["api", "workspace"],
  ["chat", "security"],
  ["security", "api"],
  ["api", "projects"],
  ["projects", "workspace"],
  ["voice", "speech"],
  ["speech", "memory"],
  ["model", "runtime"],
  ["runtime", "api"],
  ["api", "ledger"],
  ["ledger", "database"],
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
      return path(run, "chat", "security", "api");
    case "approval.decided":
      return path(run, "security", "api", "events", "chat");
    case "tool.started":
      return path(run, "gateway", "tools", "api");
    case "tool.executed":
      return path(run, "tools", "api", "database");
    case "tool.denied":
      return path(run, "security", "api", "events");
    case "voice.state_changed": {
      const state = String((e.payload as Record<string, unknown>).state);
      if (state === "listening") return path(run, "chat", "voice", "api");
      if (state === "speaking") return path(run, "api", "voice", "events", "chat");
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
    if (!c) return { level: "unknown", detail: "status unknown" };
    return c.status === "ok" ? { level: "ok", detail: "ready" } : { level: "down", detail: c.status };
  };
  const gateway = component("runtime");
  const busy = (base: HubState, on: boolean, detail: string): HubState => (base.level === "ok" && on ? { level: "working", detail } : base);
  const connected = i.connection === "connected";
  const api: HubState = i.apiError
    ? { level: "down", detail: "not reachable" }
    : apiUp
      ? { level: "ok", detail: "ready" }
      : { level: "unknown", detail: "checking" };
  const model: HubState = i.fixture
    ? { level: "unknown", detail: "none (test fixture)" }
    : gateway.level !== "ok"
      ? { level: "unknown", detail: "status unknown" }
      : executing === 0
        ? { level: "ok", detail: "waiting" }
        : { level: "working", detail: streaming ? "writing tokens" : "loading or thinking" };
  const db = component("database");
  return {
    chat: busy({ level: "ok", detail: "idle" }, i.runs.length > 0, `${i.runs.length} awaiting reply`),
    api: busy(api, i.runs.length > 0, `${i.runs.length} active run${i.runs.length === 1 ? "" : "s"}`),
    database: db.level === "ok" ? { level: "ok", detail: "Postgres ready" } : db,
    gateway: busy(gateway, executing > 0, `orchestrating ${executing}`),
    model,
    events: busy(
      connected ? { level: "ok", detail: "SSE connected" } : { level: "down", detail: i.connection },
      i.rate > 0,
      `${i.rate.toFixed(0)} updates/s`,
    ),
    voice: busy({ level: "ok", detail: "mic / TTS ready" }, false, "in session"),
    tools: busy({ level: api.level === "ok" ? "ok" : api.level, detail: "allowlist armed" }, executing > 0, "tool calls possible"),
    memory: busy(db.level === "ok" ? { level: "ok", detail: "pgvector ready" } : db, false, "recalling"),
    agents: busy(gateway.level === "ok" ? { level: "ok", detail: "factory ready" } : gateway, false, "specialist run"),
    workspace: busy(api.level === "ok" ? { level: "ok", detail: "artifacts ready" } : api, false, "writing files"),
    security: busy(api.level === "ok" ? { level: "ok", detail: "policy on" } : api, false, "awaiting approval"),
    projects: busy(api.level === "ok" ? { level: "ok", detail: "DAG factory ready" } : api, false, "project run"),
    speech: busy(db.level === "ok" ? { level: "ok", detail: "lexicon ready" } : db, false, "learning"),
    runtime: busy(gateway.level === "ok" ? { level: "ok", detail: "workers ready" } : gateway, executing > 0, "busy"),
    ledger: busy(db.level === "ok" ? { level: "ok", detail: "audit ready" } : db, false, "recording"),
  };
}

export function elapsed(since: string, now: number): string {
  const s = Math.max(0, Math.floor((now - Date.parse(since)) / 1000));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}
