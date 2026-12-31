import type { VoidEvent } from "@void/contracts";

/** What the reply being written, or the last one, used. Every number comes from an event of that one run. */
export interface Meter {
  run: string | null;
  model: string;
  mode: string;
  phase: "idle" | "queued" | "thinking" | "tool" | "writing" | "done" | "stopped" | "failed";
  promptTokens: number | null;
  /** Counted by the model once it is done; until then `written` estimates it from the text so far. */
  completionTokens: number | null;
  written: number;
  tools: number;
  tool: string | null;
  startedAt: number | null;
  endedAt: number | null;
}

export const EMPTY_METER: Meter = {
  run: null,
  model: "",
  mode: "",
  phase: "idle",
  promptTokens: null,
  completionTokens: null,
  written: 0,
  tools: 0,
  tool: null,
  startedAt: null,
  endedAt: null,
};

const ENDED: Readonly<Record<string, Meter["phase"]>> = { succeeded: "done", failed: "failed", cancelled: "stopped" };

function count(...values: unknown[]): number | null {
  for (const v of values) if (typeof v === "number" && Number.isFinite(v)) return v;
  return null;
}

/** "picture" or "video", when one was asked for with its button. */
function made(value: unknown): string | null {
  const kind = typeof value === "object" && value !== null ? (value as { kind?: unknown }).kind : null;
  return kind === "picture" || kind === "video" ? kind : null;
}

export function readMeter(m: Meter, e: VoidEvent, fallbackModel: string): Meter {
  const p = e.payload as Record<string, unknown>;
  const at = Date.parse(e.timestamp) || Date.now();
  if (e.type === "conversation.user_submitted")
    return {
      ...EMPTY_METER,
      run: e.run_id ?? null,
      model: typeof p.model === "string" ? p.model : fallbackModel,
      mode: made(p.make) ?? (p.deep === true ? "deep" : p.reasoning === false ? "quick" : "balanced"),
      phase: "queued",
      startedAt: at,
    };
  // Tasks and other chats stream too; mixing them in would show numbers that belong to nothing.
  if (m.startedAt === null || (m.run && e.run_id && e.run_id !== m.run)) return m;
  switch (e.type) {
    case "run.state.changed": {
      const status = String(p.status ?? "");
      const end = ENDED[status];
      if (end) return { ...m, phase: end, tool: null, endedAt: m.endedAt ?? at };
      return status === "running" && m.phase === "queued" ? { ...m, phase: "thinking" } : m;
    }
    case "model.thinking.delta":
      return m.phase === "thinking" ? m : { ...m, phase: "thinking" };
    case "model.stream.delta": {
      const delta = typeof p.delta === "string" ? p.delta : "";
      return { ...m, phase: "writing", written: m.written + delta.length / 4 };
    }
    case "tool.started":
      return { ...m, phase: "tool", tools: m.tools + 1, tool: String(p.label ?? p.tool ?? "tool") };
    case "tool.executed":
    case "tool.denied":
      return { ...m, tool: null, phase: "thinking" };
    case "model.stream.completed": {
      const usage = (p.usage ?? {}) as Record<string, unknown>;
      return {
        ...m,
        phase: "done",
        tool: null,
        endedAt: at,
        promptTokens: count(usage.prompt_tokens, usage.input_tokens),
        completionTokens: count(usage.completion_tokens, usage.output_tokens),
      };
    }
    default:
      return m;
  }
}

export function lasted(m: Meter, now: number): string {
  if (m.startedAt === null) return "0s";
  const s = Math.max(0, Math.round(((m.endedAt ?? now) - m.startedAt) / 1000));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}
