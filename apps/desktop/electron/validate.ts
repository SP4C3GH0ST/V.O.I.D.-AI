import type { ConversationPatch } from "@void/contracts";
import {
  MAX_COPY_CHARS,
  MAX_MESSAGE_CHARS,
  MAX_QUERY_CHARS,
  MAX_SPEAK_CHARS,
  MAX_TITLE_CHARS,
  MAX_TOOL_ARGS_CHARS,
  type FrameReport,
  type SendOptions,
  type ToolExecuteRequest,
  type ToolRequest,
} from "./bridge";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export class InvalidInput extends Error {}

export function uuid(value: unknown, name: string): string {
  if (typeof value !== "string" || !UUID.test(value)) throw new InvalidInput(`${name} must be a UUID`);
  return value.toLowerCase();
}

export function messageText(value: unknown): string {
  if (typeof value !== "string") throw new InvalidInput("message must be text");
  if (value.trim().length === 0) throw new InvalidInput("message is empty");
  if (value.length > MAX_MESSAGE_CHARS) throw new InvalidInput(`message exceeds ${MAX_MESSAGE_CHARS} characters`);
  return value;
}

function record(value: unknown, name: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) throw new InvalidInput(`${name} invalid`);
  return value as Record<string, unknown>;
}

/** The API decides which models are allowed; this only guarantees the shape. */
export function sendOptions(value: unknown): SendOptions {
  const v = record(value, "send options");
  if (typeof v.model !== "string" || v.model.length > 128) throw new InvalidInput("model invalid");
  return { model: v.model, reasoning: bool(v.reasoning, "reasoning"), spoken: bool(v.spoken, "spoken") };
}

export function conversationPatch(value: unknown): ConversationPatch {
  const v = record(value, "conversation change");
  const patch: ConversationPatch = {};
  if (v.title !== undefined) {
    if (typeof v.title !== "string" || !v.title.trim()) throw new InvalidInput("title is empty");
    if (v.title.trim().length > MAX_TITLE_CHARS) throw new InvalidInput(`title exceeds ${MAX_TITLE_CHARS} characters`);
    patch.title = v.title.trim();
  }
  if (v.pinned !== undefined) patch.pinned = bool(v.pinned, "pinned");
  return patch;
}

export function searchQuery(value: unknown): string {
  if (value === undefined) return "";
  if (typeof value !== "string" || value.length > MAX_QUERY_CHARS) throw new InvalidInput("search text invalid");
  return value.trim();
}

export function copyText(value: unknown): string {
  if (typeof value !== "string" || value.length > MAX_COPY_CHARS) throw new InvalidInput("text cannot be copied");
  return value;
}

export function toolName(value: unknown): string {
  if (typeof value !== "string" || !/^[a-z][a-z0-9_.]{0,63}$/.test(value)) throw new InvalidInput("tool name invalid");
  return value;
}

function toolArgs(value: unknown): Record<string, unknown> {
  const v = record(value, "tool arguments");
  if (JSON.stringify(v).length > MAX_TOOL_ARGS_CHARS) throw new InvalidInput("tool arguments too large");
  return v;
}

/** Shape only; the API re-validates every argument against the tool's fixed schema. */
export function toolRequest(value: unknown): ToolRequest {
  const v = record(value, "tool request");
  return { tool: toolName(v.tool), args: v.args === undefined ? {} : toolArgs(v.args) };
}

export function toolExecuteRequest(value: unknown): ToolExecuteRequest {
  const v = record(value, "tool execution");
  const base = toolRequest(v);
  return { ...base, approvalId: v.approvalId === undefined || v.approvalId === null ? null : uuid(v.approvalId, "approval id") };
}

/** Shape only; the API confines the path to V.O.I.D.'s workspace. */
export function workspacePath(value: unknown): string {
  if (typeof value !== "string" || !value || value.length > 400) throw new InvalidInput("file path invalid");
  return value;
}

export function speakText(value: unknown): string {
  if (typeof value !== "string" || !value.trim() || value.length > MAX_SPEAK_CHARS) {
    throw new InvalidInput("speech text invalid");
  }
  return value;
}

export function bool(value: unknown, name: string): boolean {
  if (typeof value !== "boolean") throw new InvalidInput(`${name} must be true or false`);
  return value;
}

function finite(value: unknown, name: string, min: number, max: number): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value < min || value > max) {
    throw new InvalidInput(`${name} out of range`);
  }
  return value;
}

function shortText(value: unknown, name: string, max: number): string {
  if (typeof value !== "string" || value.length > max) throw new InvalidInput(`${name} invalid`);
  return value.replace(/[^\x20-\x7e]/g, "?");
}

/** Frame reports are logged, so every field is checked and reduced to printable ASCII. */
export function frameReport(value: unknown): FrameReport {
  if (typeof value !== "object" || value === null) throw new InvalidInput("frame report invalid");
  const v = value as Record<string, unknown>;
  if (v.view !== "main" && v.view !== "orb") throw new InvalidInput("frame report view invalid");
  return {
    view: v.view,
    status: shortText(v.status, "status", 32),
    avgFps: finite(v.avgFps, "avgFps", 0, 1000),
    p50Ms: finite(v.p50Ms, "p50Ms", 0, 60_000),
    p95Ms: finite(v.p95Ms, "p95Ms", 0, 60_000),
    particles: finite(v.particles, "particles", 0, 1_000_000),
    quality: finite(v.quality, "quality", 0, 1),
    gpu: shortText(v.gpu, "gpu", 200),
  };
}

/** The API URL must stay on loopback; the main process refuses to send the token anywhere else. */
export function loopbackUrl(value: string): URL {
  const url = new URL(value);
  if (url.protocol !== "http:" || !["127.0.0.1", "localhost", "[::1]"].includes(url.hostname)) {
    throw new InvalidInput("VOID_API_URL must be http on loopback");
  }
  return url;
}
