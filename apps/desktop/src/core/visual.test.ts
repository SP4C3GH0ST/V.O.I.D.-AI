import { describe, expect, it } from "vitest";
import { QualityGovernor, runSeed, summarizeFrames, visualTarget } from "./visual";

describe("visual mapping", () => {
  it("gives each state a distinct, bounded target", () => {
    const executing = visualTarget("executing", "cyan", 1);
    const idle = visualTarget("idle", "cyan", 1);
    const stopped = visualTarget("stopped", "cyan", 1);
    expect(executing.energy).toBeGreaterThan(idle.energy);
    expect(executing.pulse).toBe(1);
    expect(visualTarget("planning", "cyan", 1).converge).toBeGreaterThan(0);
    expect(stopped.timeScale).toBeLessThan(0.1);
    expect(visualTarget("error", "cyan", 1).colorA[0]).toBeGreaterThan(visualTarget("error", "cyan", 1).colorA[2]);
    expect(visualTarget("idle", "amber", 1).hot).not.toEqual(idle.hot);
    expect(visualTarget("idle", "cyan", 1).hot[2]).toBeGreaterThan(visualTarget("idle", "cyan", 1).hot[0]);
    expect(visualTarget("idle", "red", 1).hot[0]).toBeGreaterThan(visualTarget("idle", "red", 1).hot[2]);
    expect(visualTarget("idle", "green", 1).hot[1]).toBeGreaterThan(visualTarget("idle", "green", 1).hot[0]);
    expect(visualTarget("idle", "cyan", 0.2).brightness).toBeLessThan(idle.brightness);
  });

  it("gives approval, listening and speaking their own targets", () => {
    const approval = visualTarget("approval", "cyan", 1);
    expect(approval.timeScale).toBeLessThan(visualTarget("idle", "cyan", 1).timeScale);
    expect(approval.colorB[0]).toBeGreaterThan(approval.colorB[2]);
    expect(visualTarget("listening", "cyan", 1).pulse).toBeGreaterThan(0);
    expect(visualTarget("speaking", "cyan", 1).energy).toBeGreaterThan(visualTarget("listening", "cyan", 1).energy);
  });

  it("keeps run seeds stable and spread", () => {
    expect(runSeed("a")).toBe(runSeed("a"));
    expect(runSeed("a")).not.toBe(runSeed("b"));
    expect(runSeed("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")).toBeGreaterThanOrEqual(0);
  });

  it("summarizes frame intervals", () => {
    const stats = summarizeFrames([33, 33, 34, 33, 50], 30000, 0.5);
    expect(stats).toMatchObject({ frames: 5, p50Ms: 33, p95Ms: 50, particles: 30000, quality: 0.5 });
    expect(stats?.avgFps).toBeCloseTo(27.5, 0);
    expect(summarizeFrames([16], 1, 1)).toBeNull();
  });
});

describe("quality governor", () => {
  it("drops fast when over budget and climbs back slowly without exceeding a recent failure", () => {
    const g = new QualityGovernor(0.2, 30_000);
    expect(g.update(60, 33, 1, 0)).toBeCloseTo(0.7);
    for (let i = 1; i <= 9; i++) g.update(33, 33, 1, i * 2000);
    expect(g.quality).toBeLessThanOrEqual(1);
    expect(g.quality).toBeGreaterThan(0.7);
    const g2 = new QualityGovernor(0.2, 30_000);
    g2.update(60, 33, 1, 0);
    for (let i = 1; i <= 30; i++) g2.update(33, 33, 1, i * 500);
    expect(g2.quality).toBeLessThanOrEqual(1);
  });

  it("respects the low-power maximum and the floor", () => {
    const g = new QualityGovernor(0.2, 30_000);
    expect(g.update(33, 33, 0.5, 0)).toBe(0.5);
    for (let i = 0; i < 20; i++) g.update(200, 33, 1, i);
    expect(g.quality).toBe(0.2);
  });
});
