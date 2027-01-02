import type { AgentProposalIn, AgentRunIn, ConversationPatch, Preferences } from "@void/contracts";
import {
  MAX_COPY_CHARS,
  MAX_MESSAGE_CHARS,
  MAX_QUERY_CHARS,
  MAX_SPEAK_CHARS,
  MAX_TITLE_CHARS,
  MAX_TOOL_ARGS_CHARS,
  SHAPES,
  type CodeContext,
  type CodeEditIn,
  type EditKey,
  type FrameReport,
  type MakeOptions,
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

/** One of the folders the API offered, or empty for its own choice. The API checks it against that list. */
export function folderChoice(value: unknown): string {
  if (typeof value !== "string" || value.length > 400) throw new InvalidInput("folder invalid");
  return value;
}

export function updateChoice(value: unknown): "now" | "close" | "later" {
  if (value !== "now" && value !== "close" && value !== "later") throw new InvalidInput("choice invalid");
  return value;
}

/** The name of a model or of a kind of work. The API knows which there are. */
export function modelName(value: unknown): string {
  if (typeof value !== "string" || !value.trim() || value.length > 200) throw new InvalidInput("model invalid");
  return value.trim();
}

/** Where a model lies: a full path on a drive of this PC. The API checks what is there. */
export function modelPlace(value: unknown): string {
  if (typeof value !== "string" || value.length > 400) throw new InvalidInput("path invalid");
  const place = value.trim().replace(/^"(.*)"$/, "$1").trim();
  if (!/^[A-Za-z]:[\\/]/.test(place)) throw new InvalidInput("Give the full path, like E:\\models\\name.gguf");
  return place;
}

function record(value: unknown, name: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) throw new InvalidInput(`${name} invalid`);
  return value as Record<string, unknown>;
}

/** The API decides which models are allowed; this only guarantees the shape. */
function makeOptions(value: unknown): MakeOptions {
  const v = record(value, "picture options");
  if (v.kind !== "picture" && v.kind !== "video") throw new InvalidInput("picture options invalid");
  const shape = SHAPES.find((s) => s === v.shape);
  if (typeof v.model !== "string" || v.model.length > 64 || shape === undefined) throw new InvalidInput("picture options invalid");
  if (typeof v.seconds !== "number" || !(v.seconds >= 0 && v.seconds <= 30)) throw new InvalidInput("video length invalid");
  return { kind: v.kind, model: v.model, shape, seconds: v.seconds, quick: bool(v.quick, "quick") };
}

export function sendOptions(value: unknown): SendOptions {
  const v = record(value, "send options");
  if (typeof v.model !== "string" || v.model.length > 128) throw new InvalidInput("model invalid");
  const research = v.researchModel ?? v.research_model;
  return {
    model: v.model,
    reasoning: bool(v.reasoning, "reasoning"),
    spoken: bool(v.spoken, "spoken"),
    ...(typeof v.deep === "boolean" ? { deep: v.deep } : {}),
    ...(v.code !== undefined && v.code !== null ? { code: codeContext(v.code) } : {}),
    ...(v.make !== undefined && v.make !== null ? { make: makeOptions(v.make) } : {}),
    ...(typeof research === "string" && research.length > 0 && research.length <= 128
      ? { researchModel: research }
      : {}),
  };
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

export function workspaceText(value: unknown): string {
  if (typeof value !== "string" || value.length > 200_000) throw new InvalidInput("file text invalid");
  return value;
}

const EDIT_KEYS: readonly EditKey[] = ["undo", "redo", "cut", "copy", "paste", "selectAll"];

export function editKey(value: unknown): EditKey {
  const found = EDIT_KEYS.find((k) => k === value);
  if (!found) throw new InvalidInput("unknown key");
  return found;
}

export function codeEdit(value: unknown): CodeEditIn {
  const v = record(value, "edit");
  const text = (key: string, most: number) => {
    const found = v[key];
    if (typeof found !== "string" || found.length > most) throw new InvalidInput(`${key} invalid`);
    return found;
  };
  const line = (key: string) => {
    const found = v[key];
    if (typeof found !== "number" || !Number.isInteger(found) || found < 1) throw new InvalidInput(`${key} invalid`);
    return found;
  };
  return { path: text("path", 400), text: text("text", 400_000), from: line("from"), to: line("to"), ask: text("ask", 4_000), model: text("model", 128) };
}

/** What the chat may know about the open editor: names, and the file that is in front. */
function codeContext(value: unknown): CodeContext {
  const v = record(value, "code context");
  const text = (key: string, most: number) => {
    const found = v[key];
    return typeof found === "string" && found ? found.slice(0, most) : null;
  };
  const files = Array.isArray(v.files) ? v.files.filter((f): f is string => typeof f === "string").slice(0, 200).map((f) => f.slice(0, 200)) : [];
  return { folder: text("folder", 120) ?? "", files, path: text("path", 400), text: text("text", 60_000), selected: text("selected", 20_000) };
}

export function speakText(value: unknown): string {
  if (typeof value !== "string" || !value.trim() || value.length > MAX_SPEAK_CHARS) {
    throw new InvalidInput("speech text invalid");
  }
  return value;
}

function stringList(value: unknown, name: string, maxItems: number, maxLen: number): string[] {
  if (!Array.isArray(value) || value.length > maxItems) throw new InvalidInput(`${name} invalid`);
  for (const item of value) {
    if (typeof item !== "string" || item.length === 0 || item.length > maxLen) {
      throw new InvalidInput(`${name} invalid`);
    }
  }
  return value as string[];
}

function boundedText(value: unknown, name: string, max: number): string {
  if (typeof value !== "string" || !value.trim() || value.length > max) throw new InvalidInput(`${name} invalid`);
  return value.trim();
}

function boundedInt(value: unknown, name: string, min: number, max: number, fallback: number): number {
  if (value === undefined) return fallback;
  if (typeof value !== "number" || !Number.isInteger(value) || value < min || value > max) {
    throw new InvalidInput(`${name} out of range`);
  }
  return value;
}

function boundedFloat(value: unknown, name: string, min: number, max: number, fallback: number): number {
  if (value === undefined) return fallback;
  if (typeof value !== "number" || !Number.isFinite(value) || value < min || value > max) {
    throw new InvalidInput(`${name} out of range`);
  }
  return value;
}

/** Shape only; the factory validates tools, scopes, caps, and secret-bearing text again server-side. */
export function agentProposal(value: unknown): AgentProposalIn {
  const v = record(value, "agent proposal");
  const lifecycle = v.lifecycle === undefined ? "persistent" : v.lifecycle;
  if (lifecycle !== "persistent" && lifecycle !== "temporary") throw new InvalidInput("lifecycle invalid");
  const modelPolicy = v.model_policy_id === undefined ? "local-default" : v.model_policy_id;
  if (typeof modelPolicy !== "string" || modelPolicy.length > 128) throw new InvalidInput("model policy invalid");
  const model = v.model === undefined ? "" : v.model;
  if (typeof model !== "string" || model.length > 128) throw new InvalidInput("model invalid");
  return {
    name: boundedText(v.name, "name", 80),
    purpose: boundedText(v.purpose, "purpose", 500),
    instruction: boundedText(v.instruction, "instruction", 4_000),
    tool_allowlist: stringList(v.tool_allowlist, "tool allowlist", 16, 64),
    memory_scopes:
      v.memory_scopes === undefined ? [] : stringList(v.memory_scopes, "memory scopes", 16, 128),
    lifecycle,
    timeout_seconds: boundedInt(v.timeout_seconds, "timeout", 1, 600, 300),
    max_steps: boundedInt(v.max_steps, "max steps", 1, 12, 6),
    max_children: boundedInt(v.max_children, "max children", 0, 3, 0),
    cost_budget_usd: boundedFloat(v.cost_budget_usd, "cost budget", 0, 10, 0),
    model_policy_id: modelPolicy,
    model,
  };
}

export function trioTopic(value: unknown): string {
  return boundedText(value, "topic", 120);
}

export function projectDemo(value: unknown): {
  topic: string;
  guidelines: string;
  name: string;
  online?: boolean;
  depth?: string;
  saves?: string[];
} {
  if (typeof value === "string") return { topic: trioTopic(value), guidelines: "", name: "" };
  const v = record(value, "project");
  const guidelines = v.guidelines === undefined || v.guidelines === null ? "" : v.guidelines;
  const name = v.name === undefined || v.name === null ? "" : v.name;
  if (typeof guidelines !== "string" || guidelines.length > 3_500) throw new InvalidInput("guidelines invalid");
  if (typeof name !== "string" || name.length > 120) throw new InvalidInput("name invalid");
  const out: {
    topic: string;
    guidelines: string;
    name: string;
    online?: boolean;
    depth?: string;
    saves?: string[];
  } = { topic: trioTopic(v.topic), guidelines: guidelines.trim(), name: name.trim() };
  if (v.online !== undefined) {
    if (typeof v.online !== "boolean") throw new InvalidInput("online invalid");
    out.online = v.online;
  }
  if (v.depth !== undefined) {
    if (typeof v.depth !== "string" || !["brief", "medium", "deep", "full", "thesis"].includes(v.depth)) {
      throw new InvalidInput("depth invalid");
    }
    out.depth = v.depth;
  }
  if (v.saves !== undefined) {
    if (!Array.isArray(v.saves) || v.saves.some((s) => typeof s !== "string" || !["note", "docx", "sheet", "ppt", "artifact"].includes(s))) {
      throw new InvalidInput("saves invalid");
    }
    out.saves = v.saves as string[];
  }
  return out;
}

export function projectAction(value: unknown): "activate" | "pause" | "archive" {
  if (value !== "activate" && value !== "pause" && value !== "archive") {
    throw new InvalidInput("project action invalid");
  }
  return value;
}

export function nodeId(value: unknown): string {
  if (typeof value !== "string" || !/^[a-z][a-z0-9_-]{0,47}$/.test(value)) {
    throw new InvalidInput("node id invalid");
  }
  return value;
}

export function agentAction(value: unknown): "activate" | "pause" | "retire" {
  if (value !== "activate" && value !== "pause" && value !== "retire") {
    throw new InvalidInput("agent action invalid");
  }
  return value;
}

/** Shape only; the agent service re-checks depth, fanout, and parent intersections. */
export function agentRunInput(value: unknown): AgentRunIn {
  const v = record(value, "agent run");
  const out: AgentRunIn = { input_text: boundedText(v.input_text, "task", 20_000) };
  if (v.parent_run_id !== undefined && v.parent_run_id !== null) {
    out.parent_run_id = uuid(v.parent_run_id, "parent run id");
  }
  if (v.child_tools !== undefined && v.child_tools !== null) {
    out.child_tools = stringList(v.child_tools, "child tools", 16, 64);
  }
  if (v.child_scopes !== undefined && v.child_scopes !== null) {
    out.child_scopes = stringList(v.child_scopes, "child scopes", 16, 128);
  }
  if (v.child_budget_usd !== undefined && v.child_budget_usd !== null) {
    out.child_budget_usd = boundedFloat(v.child_budget_usd, "child budget", 0, 10, 0);
  }
  return out;
}

const LEARN_STEPS = ["owner", "commands", "own", "stoptest", "who", "finish"] as const;
export type LearnStep = (typeof LEARN_STEPS)[number];

export function learnStep(value: unknown): LearnStep {
  if (!LEARN_STEPS.includes(value as LearnStep)) throw new InvalidInput("invalid setup step");
  return value as LearnStep;
}

export function voiceName(value: unknown): string {
  if (typeof value !== "string") throw new InvalidInput("invalid voice name");
  const name = value.trim();
  if (!/^[A-Za-z][A-Za-z0-9 .'-]{0,39}$/.test(name)) throw new InvalidInput("invalid voice name");
  return name;
}

export function noticeId(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) throw new InvalidInput("invalid notification");
  return value;
}

export function preferences(value: unknown): Preferences {
  const v = (typeof value === "object" && value !== null ? value : {}) as Record<string, unknown>;
  if (v.power !== "auto" && v.power !== "low" && v.power !== "full") throw new InvalidInput("invalid power mode");
  return {
    power: v.power,
    announce: bool(v.announce, "announce"),
    listen_for_answer: bool(v.listen_for_answer, "listen_for_answer"),
    learn: bool(v.learn, "learn"),
  };
}

/** 0, or a width that can be a window's. */
export function paneWidth(value: unknown): number {
  if (value === 0) return 0;
  return Math.round(finite(value, "width", 400, 10_000));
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
