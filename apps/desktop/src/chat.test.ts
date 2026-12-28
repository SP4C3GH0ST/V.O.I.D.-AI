import { describe, expect, it } from "vitest";
import type { VoidEvent } from "@void/contracts";
import { activeRunId, addEvents, chatListChanged, collapseFileSteps, foldMessages, removeConversation, toMarkdown, type EventStore } from "./chat";
import { replyOutcome } from "./conversation/useTalk";

const CONV = "11111111-1111-1111-1111-111111111111";
const RUN = "22222222-2222-2222-2222-222222222222";

function ev(seq: number, type: VoidEvent["type"], payload: Record<string, unknown>): VoidEvent {
  return {
    schema_version: 1,
    seq,
    id: `00000000-0000-0000-0000-${String(seq).padStart(12, "0")}`,
    timestamp: "2026-12-24T00:00:00Z",
    type,
    actor: "test",
    correlation_id: RUN,
    conversation_id: CONV,
    run_id: RUN,
    payload,
    sensitivity: "private",
  };
}

const RUN_EVENTS = [
  ev(1, "conversation.user_submitted", { text: "hi", model: "ollama/qwen3:8b" }),
  ev(2, "run.state.changed", { status: "queued" }),
  ev(3, "run.state.changed", { status: "running" }),
  ev(4, "model.stream.delta", { delta: "Hel" }),
  ev(5, "model.stream.delta", { delta: "lo" }),
  ev(6, "model.stream.completed", { text: "Hello" }),
  ev(7, "run.state.changed", { status: "succeeded" }),
];

describe("chat event folding", () => {
  it("builds the turn from events", () => {
    const store = addEvents(new Map(), RUN_EVENTS);
    const messages = foldMessages(store.get(CONV));
    expect(messages.map((m) => [m.role, m.text, m.status])).toEqual([
      ["user", "hi", undefined],
      ["assistant", "Hello", "succeeded"],
    ]);
    expect(activeRunId(messages)).toBeNull();
  });

  it("ignores duplicates delivered by both history and the live stream", () => {
    let store: EventStore = new Map();
    store = addEvents(store, RUN_EVENTS.slice(0, 5));
    store = addEvents(store, RUN_EVENTS.slice(3));
    store = addEvents(store, RUN_EVENTS);
    expect(store.get(CONV)?.size).toBe(7);
    expect(foldMessages(store.get(CONV))[1]?.text).toBe("Hello");
  });

  it("orders late history before newer live events", () => {
    let store: EventStore = new Map();
    store = addEvents(store, [RUN_EVENTS[4]!]);
    store = addEvents(store, RUN_EVENTS.slice(0, 4));
    const reply = foldMessages(store.get(CONV))[1];
    expect(reply?.text).toBe("Hello");
    expect(reply?.status).toBe("streaming");
  });

  it("keeps an unchanged store identity when nothing is new", () => {
    const store = addEvents(new Map(), RUN_EVENTS);
    expect(addEvents(store, RUN_EVENTS)).toBe(store);
  });

  it("rebuilds a finished reply from history without its deltas", () => {
    const history = RUN_EVENTS.filter((e) => e.type !== "model.stream.delta");
    expect(foldMessages(addEvents(new Map(), history).get(CONV))[1]).toMatchObject({ text: "Hello", status: "succeeded" });
  });

  it("records the model and duration", () => {
    const end = { ...RUN_EVENTS[6]!, timestamp: "2026-12-24T00:00:04Z" };
    const reply = foldMessages(addEvents(new Map(), [...RUN_EVENTS.slice(0, 6), end]).get(CONV))[1];
    expect(reply?.model).toBe("ollama/qwen3:8b");
    expect(reply!.endedAt! - reply!.startedAt!).toBe(4000);
  });

  it("events of one conversation leave another conversation's events untouched", () => {
    const before = addEvents(new Map(), RUN_EVENTS);
    const other = { ...ev(9, "model.stream.delta", { delta: "x" }), conversation_id: "33333333-3333-3333-3333-333333333333" };
    expect(addEvents(before, [other]).get(CONV)).toBe(before.get(CONV));
  });

  it("exports Markdown and removes a conversation", () => {
    const store = addEvents(new Map(), RUN_EVENTS);
    expect(toMarkdown("T", foldMessages(store.get(CONV)))).toBe("# T\n\n**You**\n\nhi\n\n**V.O.I.D.**\n\nHello\n");
    expect(removeConversation(store, CONV).size).toBe(0);
    expect(removeConversation(store, "nope")).toBe(store);
  });

  it("reports the active run and a failure reason", () => {
    const running = foldMessages(addEvents(new Map(), RUN_EVENTS.slice(0, 4)).get(CONV));
    expect(activeRunId(running)).toBe(RUN);
    const failed = foldMessages(
      addEvents(new Map(), [...RUN_EVENTS.slice(0, 4), ev(8, "run.state.changed", { status: "failed", error: "gateway down" })]).get(CONV),
    );
    expect(failed[1]?.status).toBe("failed");
    expect(failed[1]?.error).toBe("gateway down");
    expect(failed[1]?.text).toBe("Hel");
  });
});

describe("tool steps", () => {
  const started = ev(4, "tool.started", { call_id: "c", tool: "web_search", label: "Searching the web" });
  const steps = (extra: VoidEvent[]) => foldMessages(addEvents(new Map(), [...RUN_EVENTS.slice(0, 3), ...extra]).get(CONV))[1]?.steps;

  it("shows a running step, then what the tool really did", () => {
    expect(steps([started])?.[0]).toMatchObject({ state: "running", label: "Searching the web" });
    const file = { name: "a.xlsx", path: "spreadsheets/a.xlsx", location: "C:\\w\\a.xlsx" };
    const done = ev(5, "tool.executed", { call_id: "c", tool: "x", verified: true, summary: "made", detail: { file } });
    expect(steps([started, done])?.[0]).toMatchObject({ state: "ok", summary: "made", file });
    const failed = ev(5, "tool.executed", { call_id: "c", tool: "x", verified: false, summary: "no", detail: {} });
    expect(steps([started, failed])?.[0]?.state).toBe("failed");
  });

  it("keeps one worker-log line when the same page is rewritten", () => {
    const file = { name: "index (6).html", path: "notes/index (6).html", location: "C:\\w\\notes\\index (6).html" };
    const firstStart = ev(4, "tool.started", { call_id: "a", tool: "create_note", label: "Writing a note" });
    const firstDone = ev(5, "tool.executed", {
      call_id: "a",
      tool: "create_note",
      verified: true,
      summary: "index (6).html: created (1308 words)",
      detail: { file },
    });
    const secondStart = ev(6, "tool.started", { call_id: "b", tool: "create_note", label: "Designing the page" });
    const secondDone = ev(7, "tool.executed", {
      call_id: "b",
      tool: "create_note",
      verified: true,
      summary: "index (6).html: created (2400 words)",
      detail: { file },
    });
    const folded = steps([firstStart, firstDone, secondStart, secondDone]);
    expect(folded).toHaveLength(1);
    expect(folded?.[0]?.summary).toBe("index (6).html: created (2400 words)");
    expect(collapseFileSteps(folded ?? [])).toHaveLength(1);
  });

  it("links https sources only", () => {
    const sources = [{ title: "ok", url: "https://a.example" }, { title: "bad", url: "javascript:alert(1)" }];
    const done = ev(5, "tool.executed", { call_id: "c", tool: "x", verified: true, summary: "", detail: { sources } });
    expect(steps([started, done])?.[0]?.sources).toEqual([{ title: "ok", url: "https://a.example" }]);
  });
});

describe("voice conversation", () => {
  it("follows only the reply of its own chat", () => {
    const done = ev(6, "model.stream.completed", { text: "Hello" });
    expect(replyOutcome(done, CONV)).toBe("completed");
    expect(replyOutcome(done, "other")).toBeNull();
    expect(replyOutcome(ev(4, "model.stream.delta", { delta: "He" }), CONV)).toBeNull();
    expect(replyOutcome(ev(7, "run.state.changed", { status: "failed" }), CONV)).toBe("ended");
  });

  it("reloads the chat list when the orb starts or finishes a turn", () => {
    expect(chatListChanged(ev(1, "conversation.user_submitted", { text: "hello" }))).toBe(true);
    expect(chatListChanged(ev(6, "model.stream.completed", { text: "Hello" }))).toBe(true);
    expect(chatListChanged(ev(4, "model.stream.delta", { delta: "He" }))).toBe(false);
    expect(chatListChanged({ ...ev(1, "conversation.user_submitted", { text: "hello" }), conversation_id: null })).toBe(false);
  });
});
