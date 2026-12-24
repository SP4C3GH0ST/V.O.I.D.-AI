import type { RunStatus, VoidEvent } from "@void/contracts";

export type MessageStatus = RunStatus | "streaming";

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
  startedAt?: number;
  endedAt?: number;
}

/** Events per conversation keyed by seq: duplicates collapse and late history merges in order. */
export type EventStore = ReadonlyMap<string, ReadonlyMap<number, VoidEvent>>;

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
  return messages;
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
