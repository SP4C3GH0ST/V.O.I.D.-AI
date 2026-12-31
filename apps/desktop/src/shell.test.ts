import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ProjectPlan, ProjectRunRecord, ProjectSchedule, VoidEvent } from "@void/contracts";
import { chatPane, offerFiles } from "./artifacts";
import { EMPTY_METER, lasted, readMeter, type Meter } from "./meter";
import { overview, reloadOverview, type Overview } from "./overview";
import { inboxItems, unreadCount } from "./unread";

const NOW = Date.parse("2026-12-30T10:00:00Z");

function event(type: string, payload: Record<string, unknown>, run = "r1", second = 0): VoidEvent {
  return { type, payload, run_id: run, timestamp: new Date(NOW + second * 1000).toISOString() } as unknown as VoidEvent;
}

const read = (events: VoidEvent[], from: Meter = EMPTY_METER) => events.reduce((m, e) => readMeter(m, e, "ollama/fallback"), from);

describe("the status strip", () => {
  const started = event("conversation.user_submitted", { model: "ollama/gemma4:12b", deep: true });

  it("follows one reply from the question to the counted tokens", () => {
    let m = read([started]);
    expect([m.phase, m.model, m.mode]).toEqual(["queued", "ollama/gemma4:12b", "deep"]);
    m = read([event("model.thinking.delta", {}), event("tool.started", { label: "Searching the web" })], m);
    expect([m.phase, m.tool, m.tools]).toEqual(["tool", "Searching the web", 1]);
    m = read([event("tool.executed", {}), event("model.stream.delta", { delta: "eight by" })], m);
    expect([m.phase, m.written, m.completionTokens]).toEqual(["writing", 2, null]);
    m = read([event("model.stream.completed", { usage: { prompt_tokens: 900, completion_tokens: 40 } }, "r1", 75)], m);
    expect([m.phase, m.promptTokens, m.completionTokens, lasted(m, NOW)]).toEqual(["done", 900, 40, "1m 15s"]);
  });

  it("does not count what another chat or a task streams", () => {
    const m = read([started, event("model.stream.delta", { delta: "from elsewhere" }, "r2")]);
    expect([m.phase, m.written]).toEqual(["queued", 0]);
    expect(read([event("model.stream.delta", { delta: "nobody asked" })])).toEqual(EMPTY_METER);
  });

  it("stops its clock when the reply was stopped", () => {
    const m = read([started, event("run.state.changed", { status: "cancelled" }, "r1", 5)]);
    expect([m.phase, lasted(m, NOW + 600_000)]).toEqual(["stopped", "5s"]);
  });
});

const plan = (id: string, status = "active") => ({ id, name: `Task ${id}`, status }) as unknown as ProjectPlan;
const run = (id: string, project: string, status: string, ended: string | null, artifacts: string[] = []) =>
  ({ id, project_id: project, status, created_at: "2026-12-30T08:00:00Z", ended_at: ended, artifacts }) as unknown as ProjectRunRecord;
const weekly = (id: string, project: string, enabled: boolean) =>
  ({ id, project_id: project, enabled, weekday: 0, hour: 9, minute: 5, next_run_at: "2027-01-04T09:05:00Z" }) as unknown as ProjectSchedule;

const some: Overview = {
  conversations: 3,
  projects: [plan("a"), plan("b"), plan("gone", "archived")],
  runs: [
    run("r1", "a", "succeeded", "2026-12-30T09:00:00Z", ["projects/a.html"]),
    run("r2", "b", "waiting_approval", null),
    run("r3", "a", "succeeded", "2026-12-01T09:00:00Z"),
    run("r4", "a", "running", null),
  ],
  schedules: [weekly("s1", "a", true), weekly("s2", "b", false), weekly("s3", "gone", true)],
  loaded: true,
  error: null,
};

describe("the inbox", () => {
  it("puts what waits for the owner first and leaves out what is old, running or archived", () => {
    const items = inboxItems(some, NOW);
    expect(items.map((i) => i.id)).toEqual(["approval:r2", "done:r1", "schedule:s1:2027-01-04T09:05:00Z", "schedule-off:s2"]);
    expect(items[1]?.files).toEqual(["projects/a.html"]);
    expect(items[2]?.text).toBe("Runs next on Monday at 09:05.");
  });

  it("counts only news that was neither read nor cleared", () => {
    const items = inboxItems(some, NOW);
    expect(unreadCount(items, new Set(), new Set())).toBe(2);
    expect(unreadCount(items, new Set(["done:r1"]), new Set())).toBe(1);
    expect(unreadCount(items, new Set(), new Set(["done:r1", "approval:r2"]))).toBe(0);
  });
});

describe("the overview", () => {
  beforeEach(() => vi.unstubAllGlobals());

  it("asks once more, not once for everyone who asked meanwhile", async () => {
    let calls = 0;
    const answer = async () => {
      calls++;
      await new Promise((r) => setTimeout(r, 5));
      return { ok: true, value: { conversations: calls, projects: [], runs: [], schedules: [] } };
    };
    vi.stubGlobal("window", { void: { overview: answer } });
    await Promise.all(Array.from({ length: 50 }, () => reloadOverview()));
    expect(calls).toBe(2);
    expect(overview.get().conversations).toBe(2);
  });
});

describe("the artifact pane", () => {
  it("opens by itself for a new file, and stays shut for an older chat", () => {
    offerFiles(chatPane, "chat", ["old.html"], false);
    expect([chatPane.get().open, chatPane.get().active]).toEqual([false, "old.html"]);
    offerFiles(chatPane, "chat", ["old.html", "new.pptx"], true);
    expect([chatPane.get().open, chatPane.get().active]).toEqual([true, "new.pptx"]);
    offerFiles(chatPane, "other", ["x.pdf"], false);
    expect([chatPane.get().open, chatPane.get().files]).toEqual([false, ["x.pdf"]]);
  });
});
