import type { VoidEvent } from "@void/contracts";
import { describe, expect, it } from "vitest";
import { getBrain } from "./brain";
import { elapsed, HUBS, hubStates, ongoing, ROUTES, signalsFor, type HubInputs, type Signal } from "./routes";
import type { ActiveRun } from "./state";

const RUN = "11111111-1111-1111-1111-111111111111";
const ev = (type: string, payload: Record<string, unknown> = {}) =>
  ({ seq: 1, type, run_id: RUN, conversation_id: null, timestamp: "2026-12-24T00:00:00Z", payload }) as unknown as VoidEvent;
const run = (status: ActiveRun["status"]): ActiveRun => ({ id: RUN, conversationId: null, status, since: "2026-12-24T00:00:00Z" });
const stops = (signals: Signal[]) =>
  signals.map((s) => {
    const [a, b] = ROUTES[s.route] ?? [];
    return s.reverse ? `${b}>${a}` : `${a}>${b}`;
  });

const ready: HubInputs = {
  connection: "connected",
  apiError: null,
  health: { status: "ok", components: [{ name: "database", status: "ok" }, { name: "runtime", status: "ok" }] } as HubInputs["health"],
  runs: [],
  fixture: false,
  rate: 0,
};

describe("routes", () => {
  it("follows the path each event really took", () => {
    expect(stops(signalsFor(ev("conversation.user_submitted"), false))).toEqual(["chat>api", "api>database"]);
    expect(stops(signalsFor(ev("model.stream.delta"), false))).toEqual(["model>gateway", "gateway>api", "api>events", "events>chat"]);
    expect(signalsFor(ev("model.stream.delta"), false).map((s) => s.hop)).toEqual([0, 1, 2, 3]);
    expect(signalsFor(ev("something.else"), false)).toEqual([]);
  });

  it("routes approvals, tools and voice along the parts they use", () => {
    expect(stops(signalsFor(ev("approval.requested"), false))).toEqual(["chat>security", "security>api"]);
    expect(stops(signalsFor(ev("approval.decided"), false))).toEqual(["security>api", "api>events", "events>chat"]);
    expect(stops(signalsFor(ev("tool.executed"), false))).toEqual(["tools>api", "api>database"]);
    expect(stops(signalsFor(ev("voice.state_changed", { state: "listening" }), false))).toEqual(["chat>voice", "voice>api"]);
    expect(stops(signalsFor(ev("voice.state_changed", { state: "speaking" }), false))).toEqual([
      "api>voice",
      "voice>events",
      "events>chat",
    ]);
    expect(signalsFor(ev("voice.state_changed", { state: "idle" }), false)).toEqual([]);
  });

  it("never shows the model working in fixture mode", () => {
    const seen = [...signalsFor(ev("model.stream.delta"), true), ...ongoing(run("running"), true)];
    expect(stops(seen).some((s) => s.includes("model"))).toBe(false);
    expect(hubStates({ ...ready, fixture: true, runs: [run("running")] }).model.level).toBe("unknown");
  });

  it("reports each part from health, connection and runs", () => {
    expect(Object.values(hubStates(ready)).every((s) => s.level === "ok" || s.level === "unknown")).toBe(true);
    expect(hubStates(ready).api.level).toBe("ok");
    expect(hubStates(ready).database.level).toBe("ok");
    const working = hubStates({ ...ready, runs: [run("running")] });
    expect(working.model).toEqual({ level: "working", detail: "loading or thinking" });
    expect(working.database.level).toBe("ok");
    const down = hubStates({ ...ready, apiError: "refused", connection: "disconnected" as HubInputs["connection"] });
    expect(down.api.level).toBe("down");
    expect(down.events.level).toBe("down");
    expect(down.database.level).toBe("unknown");
  });

  it("formats elapsed time", () => {
    expect(elapsed("2026-12-24T00:00:00Z", Date.parse("2026-12-24T00:00:09Z"))).toBe("9 s");
    expect(elapsed("2026-12-24T00:00:00Z", Date.parse("2026-12-24T00:01:05Z"))).toBe("1 min 05 s");
  });
});

describe("brain geometry", () => {
  it("is finite, split down the middle and longer than it is wide", () => {
    const { body, points, links } = getBrain(true);
    expect(body.getAttribute("position").array.every(Number.isFinite)).toBe(true);
    body.computeBoundingBox();
    const box = body.boundingBox;
    if (!box) throw new Error("no bounds");
    expect(box.max.z - box.min.z).toBeGreaterThan((box.max.x - box.min.x) * 1.1);
    const p = body.getAttribute("position");
    let inFissure = 0;
    for (let i = 0; i < p.count; i++) if (Math.abs(p.getX(i)) < 0.02 && p.getY(i) > 0.3) inFissure++;
    expect(inFissure).toBe(0);
    expect(points.getAttribute("position").count).toBe(9000);
    expect(links.getAttribute("position").count).toBeGreaterThan(100);
    expect(HUBS).toHaveLength(16);
  });
});
