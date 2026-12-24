import { describe, expect, it } from "vitest";
import type { Health, Run, VoidEvent } from "@void/contracts";
import {
  applyEvents,
  deriveView,
  EMPTY_MODEL,
  ERROR_HOLD_MS,
  seedApprovals,
  seedRuns,
  seedVoice,
  STOPPED_HOLD_MS,
  type Inputs,
} from "./state";

const CONV = "11111111-1111-1111-1111-111111111111";
const RUN_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
const RUN_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb";
const T0 = Date.parse("2026-12-24T00:00:00Z");

let seq = 0;
function ev(type: VoidEvent["type"], run: string | null, payload: Record<string, unknown> = {}, atMs = 0): VoidEvent {
  seq += 1;
  return {
    schema_version: 1,
    seq,
    id: `00000000-0000-0000-0000-${String(seq).padStart(12, "0")}`,
    timestamp: new Date(T0 + atMs).toISOString(),
    type,
    actor: "test",
    correlation_id: run,
    conversation_id: run ? CONV : null,
    run_id: run,
    payload,
    sensitivity: "private",
  };
}

const OK: Health = { status: "ok", components: [{ name: "database", status: "ok" }, { name: "runtime", status: "ok" }] };
const LIVE: Inputs = { connection: "connected", apiReachable: true, health: OK };

describe("core state", () => {
  it("follows a run from queued to executing to idle", () => {
    let m = applyEvents(EMPTY_MODEL, [ev("conversation.user_submitted", RUN_A), ev("run.state.changed", RUN_A, { status: "queued" })]);
    expect(deriveView(m, LIVE, T0).status).toBe("planning");
    m = applyEvents(m, [ev("run.state.changed", RUN_A, { status: "running" }), ev("model.stream.delta", RUN_A, { delta: "x" })]);
    const view = deriveView(m, LIVE, T0);
    expect(view.status).toBe("executing");
    expect(view.runs.map((r) => [r.id, r.status])).toEqual([[RUN_A, "streaming"]]);
    m = applyEvents(m, [ev("run.state.changed", RUN_A, { status: "succeeded" })]);
    expect(deriveView(m, LIVE, T0)).toMatchObject({ status: "idle", runs: [] });
  });

  it("shows one satellite per real run and counts them", () => {
    const m = applyEvents(EMPTY_MODEL, [
      ev("conversation.user_submitted", RUN_A),
      ev("conversation.user_submitted", RUN_B, {}, 10),
      ev("run.state.changed", RUN_A, { status: "running" }),
    ]);
    const view = deriveView(m, LIVE, T0);
    expect(view.runs.map((r) => r.id)).toEqual([RUN_A, RUN_B]);
    expect(view.detail).toBe("1 run executing");
  });

  it("ignores replayed duplicates", () => {
    const events = [ev("conversation.user_submitted", RUN_A), ev("run.state.changed", RUN_A, { status: "cancelled" })];
    const once = applyEvents(EMPTY_MODEL, events);
    expect(applyEvents(once, events)).toBe(once);
  });

  it("holds stopped, then settles; a new message clears it", () => {
    let m = applyEvents(EMPTY_MODEL, [
      ev("conversation.user_submitted", RUN_A),
      ev("run.state.changed", RUN_A, { status: "cancelled" }),
      ev("system.stopped", null, { cancelled_runs: [RUN_A] }),
    ]);
    expect(deriveView(m, LIVE, T0 + 100).status).toBe("stopped");
    expect(deriveView(m, LIVE, T0 + STOPPED_HOLD_MS + 1).status).toBe("idle");
    m = applyEvents(m, [ev("conversation.user_submitted", RUN_B, {}, 200)]);
    expect(deriveView(m, LIVE, T0 + 300).status).toBe("planning");
  });

  it("stopped outranks error, error outranks executing", () => {
    let m = applyEvents(EMPTY_MODEL, [
      ev("conversation.user_submitted", RUN_A),
      ev("run.state.changed", RUN_A, { status: "running" }),
      ev("conversation.user_submitted", RUN_B),
      ev("run.state.changed", RUN_B, { status: "failed", error: "boom" }),
    ]);
    expect(deriveView(m, LIVE, T0)).toMatchObject({ status: "error", detail: "boom" });
    expect(deriveView(m, LIVE, T0 + ERROR_HOLD_MS + 1).status).toBe("executing");
    m = applyEvents(m, [ev("system.stopped", null, { cancelled_runs: [RUN_A] })]);
    expect(deriveView(m, LIVE, T0).status).toBe("stopped");
  });

  it("reports unhealthy components as error for as long as they are unhealthy", () => {
    const degraded: Health = {
      status: "degraded",
      components: [{ name: "database", status: "ok" }, { name: "runtime", status: "degraded", detail: "starting" }],
    };
    expect(deriveView(EMPTY_MODEL, { ...LIVE, health: degraded }, T0)).toMatchObject({
      status: "error",
      detail: "runtime: starting",
    });
  });

  it("is disconnected without the API or the event stream, whatever else is known", () => {
    const m = applyEvents(EMPTY_MODEL, [ev("system.stopped", null, {})]);
    expect(deriveView(m, { ...LIVE, apiReachable: false }, T0).status).toBe("disconnected");
    expect(deriveView(m, { ...LIVE, connection: "reconnecting" }, T0)).toMatchObject({
      status: "disconnected",
      detail: "event stream reconnecting",
    });
  });

  it("an approval waiting for a decision outranks a running reply, then clears", () => {
    let m = applyEvents(EMPTY_MODEL, [
      ev("conversation.user_submitted", RUN_A),
      ev("run.state.changed", RUN_A, { status: "running" }),
      ev("approval.requested", null, { approval_id: "ap-1" }),
    ]);
    expect(deriveView(m, LIVE, T0)).toMatchObject({ status: "approval", detail: "1 approval needed" });
    m = applyEvents(m, [ev("approval.decided", null, { approval_id: "ap-1", decision: "denied" })]);
    expect(deriveView(m, LIVE, T0).status).toBe("executing");
  });

  it("speaking outranks executing and listening sits below planning", () => {
    const busy = applyEvents(EMPTY_MODEL, [
      ev("conversation.user_submitted", RUN_A),
      ev("run.state.changed", RUN_A, { status: "running" }),
    ]);
    expect(deriveView(seedVoice(busy, "speaking"), LIVE, T0).status).toBe("speaking");
    expect(deriveView(seedVoice(busy, "listening"), LIVE, T0).status).toBe("executing");
    expect(deriveView(seedVoice(EMPTY_MODEL, "listening"), LIVE, T0).status).toBe("listening");
    expect(deriveView(seedVoice(EMPTY_MODEL, "nonsense"), LIVE, T0).status).toBe("idle");
  });

  it("seeds pending approvals after reconnect", () => {
    const pending = { id: "ap-9", status: "pending" } as Parameters<typeof seedApprovals>[1][number];
    const done = { id: "ap-8", status: "consumed" } as Parameters<typeof seedApprovals>[1][number];
    const m = seedApprovals(EMPTY_MODEL, [pending, done]);
    expect(deriveView(m, LIVE, T0).status).toBe("approval");
  });

  it("seeds runs that started before the window opened", () => {
    const run: Run = {
      id: RUN_A,
      conversation_id: CONV,
      status: "running",
      model: "ollama/qwen3:8b",
      runtime: "fixture",
      created_at: "2026-12-24T00:00:00Z",
      started_at: "2026-12-24T00:00:01Z",
    };
    const m = seedRuns(EMPTY_MODEL, [run, { ...run, id: RUN_B, status: "succeeded" }]);
    expect(deriveView(m, LIVE, T0).runs.map((r) => [r.id, r.status])).toEqual([[RUN_A, "running"]]);
  });
});
