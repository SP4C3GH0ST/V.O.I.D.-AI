import type { ChatMessage, ToolStep } from "../chat";

/** One plain line about everything that was done for a reply, such as "Searched the web, read 2 pages". */
export function trailSummary(message: Pick<ChatMessage, "steps" | "trail">): string {
  const done = (message.steps ?? []).filter((s) => s.tool !== "load_model");
  const parts: string[] = [];
  const counts = new Map<string, { n: number; step: ToolStep }>();
  for (const step of done) {
    const key = GROUP[step.tool] ?? step.tool;
    const seen = counts.get(key);
    if (seen) seen.n++;
    else counts.set(key, { n: 1, step });
  }
  for (const [key, { n, step }] of counts) parts.push(phrase(key, n, step));
  if (parts.length === 0) {
    const seconds = thoughtSeconds(message);
    if (seconds !== null) return seconds < 1 ? "Thought for a moment" : `Thought for ${duration(seconds)}`;
    return (message.steps ?? []).length > 0 ? "Loaded the model" : "";
  }
  const shown = parts.length > 3 ? [...parts.slice(0, 2), `${parts.length - 2} more steps`] : parts;
  const line = shown.length > 1 ? `${shown.slice(0, -1).join(", ")} and ${shown.at(-1)}` : (shown[0] ?? "");
  return line.charAt(0).toUpperCase() + line.slice(1);
}

export function thoughtSeconds(message: Pick<ChatMessage, "trail">): number | null {
  const thoughts = (message.trail ?? []).flatMap((t) => (t.kind === "thought" ? [t.seconds ?? 0] : []));
  return thoughts.length ? thoughts.reduce((a, b) => a + b, 0) : null;
}

export function duration(seconds: number): string {
  if (seconds < 60) return `${Math.max(1, Math.round(seconds))} s`;
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)} min ${whole % 60} s`;
}

/** Clicks and looks say the same thing many times; they are one kind of work. */
const GROUP: Record<string, string> = {
  news_search: "news",
  web_search: "web",
  read_page: "page",
  read_article: "page",
  screen_see: "screen",
  screen_read: "screen",
  screen_click: "screen",
  screen_click_at: "screen",
  screen_type: "screen",
  screen_keys: "screen",
  screen_press: "screen",
  screen_scroll: "screen",
  browser_search: "browser",
  browser_play: "browser",
  browser_look: "browser",
  browser_click: "browser",
  browser_type: "browser",
  open_website: "browser",
  create_document: "file",
  create_spreadsheet: "file",
  create_note: "file",
  create_report: "file",
  create_presentation: "file",
  create_pdf: "file",
  create_page: "file",
  write_part: "write",
  run_python: "code",
  run_shell: "code",
  run_script: "code",
  remember: "memory",
  remember_routine: "memory",
  recall_memory: "recall",
  list_memories: "recall",
};

function phrase(key: string, n: number, step: ToolStep): string {
  const on = step.target && step.target.length <= 40 ? ` ${step.target}` : "";
  switch (key) {
    case "web":
      return "searched the web";
    case "news":
      return "checked the news";
    case "page":
      return n === 1 ? "read a page" : `read ${n} pages`;
    case "screen":
      return "worked on the screen";
    case "browser":
      return "used the browser";
    case "file":
      return n === 1 ? (step.file ? `made ${step.file.name}` : "made a file") : `made ${n} files`;
    case "make_picture":
      return n === 1 ? "painted a picture" : `painted ${n} pictures`;
    case "make_video":
      return n === 1 ? "filmed a video" : `filmed ${n} videos`;
    case "write":
      return "wrote it part by part";
    case "code":
      return n === 1 ? "ran code" : `ran code ${n} times`;
    case "memory":
      return "saved to memory";
    case "recall":
      return "checked memory";
    case "open_app":
      return on ? `opened${on}` : "opened an app";
    case "app_search":
      return "searched in the app";
    case "app_open_result":
      return "opened the result";
    default: {
      const label = pastTense(step.label);
      return label.charAt(0).toLowerCase() + label.slice(1);
    }
  }
}

/** What V.O.I.D. does right now, as a line that ends in dots. */
export function nowDoing(m: Pick<ChatMessage, "trail" | "stage" | "status" | "reasoning">): string {
  const last = m.trail?.at(-1);
  if (last?.kind === "step" && last.step.state === "running") {
    const { label, target, tool } = last.step;
    // A picture or video takes a while; which step it is at says more than its name.
    if ((tool === "make_picture" || tool === "make_video" || tool === "set_up_pictures") && m.stage) return `${m.stage}\u2026`;
    return target && target.length <= 48 ? `${label}: ${target}\u2026` : `${label}\u2026`;
  }
  if (last?.kind === "thought" && last.seconds === null) return "Thinking\u2026";
  if (m.stage) return `${m.stage.replace(/[.\u2026]+$/, "")}\u2026`;
  if (m.status === "queued") return "Queued\u2026";
  if (last) return "Working out the next step\u2026";
  return m.reasoning ? "Thinking\u2026" : "One moment\u2026";
}

const PAST: Record<string, string> = {
  Reading: "Read",
  Making: "Made",
  Lighting: "Lit",
  Writing: "Wrote",
  Running: "Ran",
  Taking: "Took",
  Setting: "Set",
  Undoing: "Undid",
  Forgetting: "Forgot",
  Typing: "Typed",
  Measuring: "Measured",
  Creating: "Created",
  Changing: "Changed",
  Closing: "Closed",
  Saving: "Saved",
  Activating: "Activated",
  Proposing: "Proposed",
};

/** "Searching the web" while it runs, "Searched the web" afterwards. */
export function pastTense(label: string): string {
  return label.replace(/^\w+ing\b/, (word) => PAST[word] ?? `${word.slice(0, -3)}ed`);
}

/**
 * Pieces of a reply that can be drawn separately, so a growing answer redraws only its last piece. Cuts are made
 * only between paragraphs that cannot belong together: never inside code, a list or an indented part.
 */
export function blocksOf(text: string): string[] {
  // A link or footnote defined at the end is used earlier, so such a text stays whole.
  if (/^\s{0,3}\[[^\]\n]+\]:/m.test(text)) return [text];
  const lines = text.split("\n");
  const blocks: string[] = [];
  let current: string[] = [];
  let fence: string | null = null;
  let inList = false;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i] ?? "";
    const mark = /^\s{0,3}(```+|~~~+)/.exec(line)?.[1];
    if (mark) fence = fence === null ? mark : line.trim().startsWith(fence) ? null : fence;
    if (/^\s{0,3}(?:[-*+]|\d+[.)])\s/.test(line)) inList = true;
    current.push(line);
    if (fence !== null || line.trim() !== "" || current.every((l) => l.trim() === "")) continue;
    const next = lines[i + 1];
    if (next === undefined || next.trim() === "" || /^\s/.test(next)) continue;
    if (inList && /^(?:[-*+]|\d+[.)])\s/.test(next)) continue;
    blocks.push(current.join("\n"));
    current = [];
    inList = false;
  }
  if (current.length) blocks.push(current.join("\n"));
  return blocks;
}

/** The last piece of a growing answer, with marks closed that are still being written, so they do not flash as text. */
export function settle(block: string): string {
  if (/^\s{0,3}(?:```|~~~)/m.test(block)) return block;
  const text = block.replace(/!?\[([^\]\n]*)\]\([^)\s]*$/, "$1");
  if ((text.match(/`/g) ?? []).length % 2) return `${text}\``;
  const marks = (text.replace(/`[^`]*`/g, "").match(/\*\*/g) ?? []).length;
  if (marks % 2 === 0) return text;
  if (text.endsWith("**")) return text.slice(0, -2);
  return text.endsWith("*") ? `${text}*` : `${text.trimEnd()}**`;
}

const ATTACHED = /(?:^|\n\n)Attached file: ([^\n]+)\nWorkspace path: [^\n]+/g;

/** What the owner wrote, apart from the files that travel along in the same message. */
export function splitAttachments(text: string): { said: string; files: string[] } {
  const found = [...text.matchAll(ATTACHED)];
  if (found.length === 0) return { said: text, files: [] };
  return { said: text.slice(0, found[0]?.index).trim(), files: [...new Set(found.map((f) => (f[1] ?? "").trim()))] };
}
