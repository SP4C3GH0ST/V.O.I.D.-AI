import type { RunStatus, VoidEvent } from "@void/contracts";
import type { MakeOptions } from "../electron/bridge";

export type MessageStatus = RunStatus | "streaming";

/** One tool V.O.I.D. ran for a reply, from its `tool.started` and `tool.executed` events. */
export interface ToolStep {
  id: string;
  tool: string;
  label: string;
  /** What it works on: the search words, the file, the app. */
  target: string;
  state: "running" | "ok" | "failed";
  summary: string;
  /** What came back, where the owner may read it. */
  output: string;
  file?: { name: string; path: string; location: string };
  image: boolean;
  /** A picture V.O.I.D. painted, not a look at the screen. */
  picture?: boolean;
  /** A video V.O.I.D. filmed, shown with a player in the answer. */
  video?: boolean;
  sources: { title: string; url: string }[];
}

/** How a reply came about, in order: reasoning, what was said in between, and each tool. */
export type TrailItem =
  | { kind: "thought"; key: string; text: string; seconds: number | null; startedAt: number }
  | { kind: "note"; key: string; text: string }
  | { kind: "step"; key: string; step: ToolStep };

/** A task V.O.I.D. made or started from this reply. */
export interface TaskRef {
  projectId: string;
  name: string;
  runId: string | null;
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
  /** Asked for with "Picture" or "Video" on: what was set, so that asking again makes it the same way. */
  make?: MakeOptions;
  startedAt?: number;
  endedAt?: number;
  steps?: ToolStep[];
  trail?: TrailItem[];
  /** What is going on while there is nothing to show yet, such as "Working out what this needs". */
  stage?: string | null;
  /** Quick answers to the question this reply asks. */
  options?: string[];
  /** An app that has to be allowed first, and the request to repeat then. */
  permission?: { app: string; again: string };
  task?: TaskRef;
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
  step.picture = detail.picture === true;
  step.video = detail.video === true;
  step.image = detail.image === true || step.picture;
  step.output = typeof detail.output === "string" ? detail.output : "";
  const file = detail.file as Record<string, unknown> | undefined;
  if (file) step.file = { name: String(file.name), path: String(file.path), location: String(file.location) };
  if (Array.isArray(detail.sources)) {
    step.sources = (detail.sources as Record<string, unknown>[])
      .map((s) => ({ title: String(s.title ?? s.url), url: String(s.url) }))
      .filter((s) => s.url.startsWith("https://"));
  }
}

function trailOf(reply: ChatMessage): TrailItem[] {
  return (reply.trail ??= []);
}

/** The reasoning still being written, if the last thing in the trail is one. */
function openThought(reply: ChatMessage) {
  const last = reply.trail?.at(-1);
  return last?.kind === "thought" && last.seconds === null ? last : null;
}

function addThought(reply: ChatMessage, key: string, at: number, text: string): void {
  const open = openThought(reply);
  if (open) open.text += text;
  else trailOf(reply).push({ kind: "thought", key, text, seconds: null, startedAt: at });
}

function closeThought(reply: ChatMessage, at: number): void {
  const open = openThought(reply);
  if (open) open.seconds = Math.max(0, (at - open.startedAt) / 1000);
}

/** The questions, quick answers and tasks stored beside a finished reply. */
function finishReply(reply: ChatMessage, p: Record<string, unknown>): void {
  if (typeof p.text === "string") reply.text = p.text;
  // Text said before a tool ran is in the trail. What ended up in the answer is not shown twice.
  if (reply.trail) reply.trail = reply.trail.filter((t) => t.kind !== "note" || !reply.text.includes(t.text.trim()));
  if (Array.isArray(p.options)) reply.options = p.options.filter((o): o is string => typeof o === "string").slice(0, 8);
  const permission = p.permission as Record<string, unknown> | undefined;
  if (permission && typeof permission.app === "string" && typeof permission.again === "string") {
    reply.permission = { app: permission.app, again: permission.again };
  }
  const task = p.task as Record<string, unknown> | undefined;
  if (task && typeof task.project_id === "string") {
    reply.task = {
      projectId: task.project_id,
      name: String(task.name ?? "Task"),
      runId: typeof task.run_id === "string" ? task.run_id : null,
    };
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
        const make = typeof p.make === "object" && p.make !== null ? { make: p.make as MakeOptions } : {};
        messages.push({ key: e.id, role: "user", text: String(p.text ?? ""), runId, ...make });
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
            ...make,
          };
          assistant.set(runId, reply);
          messages.push(reply);
        }
        break;
      }
      case "model.stream.delta": {
        const reply = runId ? assistant.get(runId) : undefined;
        if (reply) {
          closeThought(reply, Date.parse(e.timestamp));
          reply.stage = null;
          reply.text += String(p.delta ?? "");
          if (!reply.status || !TERMINAL.has(reply.status)) reply.status = "streaming";
        }
        break;
      }
      case "model.thinking.delta": {
        const reply = runId ? assistant.get(runId) : undefined;
        if (reply) {
          reply.stage = null;
          addThought(reply, e.id, Date.parse(e.timestamp), String(p.delta ?? ""));
        }
        break;
      }
      case "model.thinking": {
        const reply = runId ? assistant.get(runId) : undefined;
        if (!reply) break;
        const open = openThought(reply);
        const seconds = typeof p.seconds === "number" ? p.seconds : 0;
        const text = String(p.text ?? "");
        if (open) Object.assign(open, { text, seconds });
        else trailOf(reply).push({ kind: "thought", key: e.id, text, seconds, startedAt: Date.parse(e.timestamp) });
        break;
      }
      case "run.stage": {
        const reply = runId ? assistant.get(runId) : undefined;
        if (reply) reply.stage = String(p.label ?? "");
        break;
      }
      case "tool.started": {
        const reply = runId ? assistant.get(runId) : undefined;
        if (reply) {
          closeThought(reply, Date.parse(e.timestamp));
          reply.stage = null;
          if (reply.text.trim()) trailOf(reply).push({ kind: "note", key: `note-${e.id}`, text: reply.text });
          reply.text = "";
          const step: ToolStep = {
            id: String(p.call_id),
            tool: String(p.tool),
            label: String(p.label ?? p.tool),
            target: typeof p.target === "string" ? p.target : "",
            state: "running",
            summary: "",
            output: "",
            image: false,
            sources: [],
          };
          (reply.steps ??= []).push(step);
          trailOf(reply).push({ kind: "step", key: step.id, step });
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
        if (reply) {
          closeThought(reply, Date.parse(e.timestamp));
          finishReply(reply, p);
        }
        break;
      }
      case "run.state.changed": {
        const reply = runId ? assistant.get(runId) : undefined;
        const status = String(p.status) as RunStatus;
        if (reply && !(status === "running" && reply.status === "streaming")) reply.status = status;
        if (reply && typeof p.error === "string") reply.error = p.error;
        if (reply && TERMINAL.has(status)) {
          reply.endedAt = Date.parse(e.timestamp);
          reply.stage = null;
          closeThought(reply, reply.endedAt);
        }
        break;
      }
      case "system.degraded": {
        messages.push({ key: e.id, role: "system", text: `Degraded: ${String(p.detail ?? "runtime unavailable")}`, runId });
        break;
      }
    }
  }
  for (const message of messages) {
    if (!message.steps?.length) continue;
    const kept = collapseFileSteps(message.steps);
    if (kept.length !== message.steps.length && message.trail) {
      message.trail = message.trail.filter((t) => t.kind !== "step" || kept.includes(t.step));
    }
    message.steps = kept;
  }
  return messages;
}

/** Keep the latest worker-log line for each created file so a rewrite is not counted twice. */
export function collapseFileSteps(steps: readonly ToolStep[]): ToolStep[] {
  const last = new Map<string, number>();
  steps.forEach((step, index) => {
    if (step.file && !step.image && !step.video) last.set(step.file.path, index);
  });
  return steps.filter((step, index) => {
    if (!step.file || step.image || step.video) return true;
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
