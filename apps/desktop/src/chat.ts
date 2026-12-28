import type { RunStatus, VoidEvent } from "@void/contracts";

export type MessageStatus = RunStatus | "streaming";

/** One tool V.O.I.D. ran for a reply, from its `tool.started` and `tool.executed` events. */
export interface ToolStep {
  id: string;
  tool: string;
  label: string;
  state: "running" | "ok" | "failed";
  summary: string;
  file?: { name: string; path: string; location: string };
  image: boolean;
  sources: { title: string; url: string }[];
}

export interface ChatMessage {
  key: string;
  role: "user" | "assistant" | "system";
  text: string;
  runId: string | null;
  status?: MessageStatus;
  error?: string;
  /** Assistant replies: which model answered, whether it reasoned first, and when the run began and ended. */
  model?: string;
  reasoning?: boolean;
  deep?: boolean;
  startedAt?: number;
  endedAt?: number;
  steps?: ToolStep[];
}

/** Events per conversation keyed by seq: duplicates collapse and late history merges in order. */
export type EventStore = ReadonlyMap<string, ReadonlyMap<number, VoidEvent>>;

/** A spoken turn from the ambient orb creates or updates a chat this window did not start. */
export function chatListChanged(e: VoidEvent): boolean {
  return Boolean(e.conversation_id) && (e.type === "conversation.user_submitted" || e.type === "model.stream.completed");
}

export function addEvents(store: EventStore, events: readonly VoidEvent[]): EventStore {
  let next: Map<string, ReadonlyMap<number, VoidEvent>> | null = null;
  for (const e of events) {
    if (!e.conversation_id) continue;
    const current = (next ?? store).get(e.conversation_id);
    if (current?.has(e.seq)) continue;
    next ??= new Map(store);
    const updated = new Map(current ?? []);
    updated.set(e.seq, e);
    next.set(e.conversation_id, updated);
  }
  return next ?? store;
}

const TERMINAL: ReadonlySet<string> = new Set(["succeeded", "failed", "cancelled"]);

function finishStep(step: ToolStep, p: Record<string, unknown>): void {
  const detail = (p.detail ?? {}) as Record<string, unknown>;
  step.state = p.verified === true ? "ok" : "failed";
  step.summary = String(p.summary ?? "");
  step.image = detail.image === true;
  const file = detail.file as Record<string, unknown> | undefined;
  if (file) step.file = { name: String(file.name), path: String(file.path), location: String(file.location) };
  if (Array.isArray(detail.sources)) {
    step.sources = (detail.sources as Record<string, unknown>[])
      .map((s) => ({ title: String(s.title ?? s.url), url: String(s.url) }))
      .filter((s) => s.url.startsWith("https://"));
  }
}

export function foldMessages(events: ReadonlyMap<number, VoidEvent> | undefined): ChatMessage[] {
  if (!events) return [];
  const messages: ChatMessage[] = [];
  const assistant = new Map<string, ChatMessage>();
  const ordered = [...events.values()].sort((a, b) => a.seq - b.seq);
  for (const e of ordered) {
    const p = e.payload as Record<string, unknown>;
    const runId = e.run_id ?? null;
    switch (e.type) {
      case "conversation.user_submitted": {
        messages.push({ key: e.id, role: "user", text: String(p.text ?? ""), runId });
        if (runId) {
          const reply: ChatMessage = {
            key: `reply-${runId}`,
            role: "assistant",
            text: "",
            runId,
            status: "queued",
            startedAt: Date.parse(e.timestamp),
            ...(typeof p.model === "string" ? { model: p.model } : {}),
            ...(typeof p.reasoning === "boolean" ? { reasoning: p.reasoning } : {}),
            ...(p.deep === true ? { deep: true } : {}),
          };
          assistant.set(runId, reply);
          messages.push(reply);
        }
        break;
      }
      case "model.stream.delta": {
        const reply = runId ? assistant.get(runId) : undefined;
        if (reply) {
          reply.text += String(p.delta ?? "");
          if (!reply.status || !TERMINAL.has(reply.status)) reply.status = "streaming";
        }
        break;
      }
      case "tool.started": {
        const reply = runId ? assistant.get(runId) : undefined;
        if (reply) {
          (reply.steps ??= []).push({
            id: String(p.call_id),
            tool: String(p.tool),
            label: String(p.label ?? p.tool),
            state: "running",
            summary: "",
            image: false,
            sources: [],
          });
        }
        break;
      }
      case "tool.executed": {
        const step = (runId ? assistant.get(runId) : undefined)?.steps?.find((s) => s.id === p.call_id);
        if (step) finishStep(step, p);
        break;
      }
      case "model.stream.completed": {
        const reply = runId ? assistant.get(runId) : undefined;
        if (reply) reply.text = String(p.text ?? reply.text);
        break;
      }
      case "run.state.changed": {
        const reply = runId ? assistant.get(runId) : undefined;
        const status = String(p.status) as RunStatus;
        if (reply && !(status === "running" && reply.status === "streaming")) reply.status = status;
        if (reply && typeof p.error === "string") reply.error = p.error;
        if (reply && TERMINAL.has(status)) reply.endedAt = Date.parse(e.timestamp);
        break;
      }
      case "system.degraded": {
        messages.push({ key: e.id, role: "system", text: `Degraded: ${String(p.detail ?? "runtime unavailable")}`, runId });
        break;
      }
    }
  }
  for (const message of messages) {
    if (message.steps?.length) message.steps = collapseFileSteps(message.steps);
  }
  return messages;
}

/** Keep the latest worker-log line for each created file so a rewrite is not counted twice. */
export function collapseFileSteps(steps: readonly ToolStep[]): ToolStep[] {
  const last = new Map<string, number>();
  steps.forEach((step, index) => {
    if (step.file && !step.image) last.set(step.file.path, index);
  });
  return steps.filter((step, index) => {
    if (!step.file || step.image) return true;
    return last.get(step.file.path) === index;
  });
}

export function activeRunId(messages: readonly ChatMessage[]): string | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i];
    if (m?.role === "assistant" && m.runId && m.status && !TERMINAL.has(m.status)) return m.runId;
  }
  return null;
}

/** Drop a deleted conversation's events. */
export function removeConversation(store: EventStore, conversationId: string): EventStore {
  if (!store.has(conversationId)) return store;
  const next = new Map(store);
  next.delete(conversationId);
  return next;
}

export function toMarkdown(title: string, messages: readonly ChatMessage[]): string {
  const turns = messages
    .filter((m) => m.role !== "system" && m.text)
    .map((m) => `**${m.role === "user" ? "You" : "V.O.I.D."}**\n\n${m.text}`);
  return [`# ${title}`, ...turns].join("\n\n") + "\n";
}
