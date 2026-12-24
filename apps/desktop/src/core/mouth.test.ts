import type { VoidEvent } from "@void/contracts";
import { describe, expect, it } from "vitest";
import { MouthTrack, REST } from "./mouth";

const event = (type: string, payload: Record<string, unknown>) => ({ type, payload }) as unknown as VoidEvent;

describe("mouth track", () => {
  it("plays each sentence at the time its sound is heard, and rests in between", () => {
    const m = new MouthTrack();
    m.accept(event("voice.mouth", { fps: 10, at_ms: 1000, track: [[0, 50], [100, 100], [0, 50]] }));
    m.accept(event("voice.mouth", { fps: 10, at_ms: 2000, track: [[80, 0, 100, 50]] }));
    expect(m.shapeAt(900)).toEqual(REST);
    expect(m.shapeAt(1050).open).toBeCloseTo(0.5);
    expect(m.shapeAt(1100)).toEqual({ open: 1, wide: 1, closed: 0, teeth: 0 });
    expect(m.shapeAt(1500)).toEqual(REST);
    expect(m.shapeAt(2000)).toEqual({ open: 0.8, wide: 0, closed: 1, teeth: 0.5 });
  });

  it("stops at once when speech is interrupted", () => {
    const m = new MouthTrack();
    m.accept(event("voice.mouth", { fps: 10, at_ms: 1000, track: [[100, 50], [100, 50]] }));
    m.accept(event("voice.state_changed", { state: "idle" }));
    expect(m.shapeAt(1050)).toEqual(REST);
  });
});
