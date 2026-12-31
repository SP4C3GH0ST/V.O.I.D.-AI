import type { VoidEvent } from "@void/contracts";

export interface MouthShape {
  /** 0 closed, 1 fully open. */
  open: number;
  /** 0 rounded (oo), 1 spread (ee). */
  wide: number;
  /** Lips pressed together: m, b, p. */
  closed: number;
  /** Lower lip on the upper teeth: f, v. */
  teeth: number;
}

export const REST: MouthShape = { open: 0, wide: 0.5, closed: 0, teeth: 0 };
const REST_ROW = [0, 50, 0, 0] as const;

interface Sentence {
  at: number;
  fps: number;
  track: readonly (readonly number[])[];
}

/** Mouth shapes the API measured from the speech it is playing, looked up by wall-clock time. */
export class MouthTrack {
  private sentences: Sentence[] = [];

  accept(e: VoidEvent): void {
    const p = e.payload as Record<string, unknown>;
    if (e.type === "voice.state_changed" && p.state !== "speaking") this.sentences = [];
    if (e.type !== "voice.mouth" || !Array.isArray(p.track)) return;
    const at = Number(p.at_ms);
    // Speech can be held in the middle of a sentence and go on later: the newest shapes count from where they begin.
    this.sentences = this.sentences.map((s) => ({ ...s, track: s.track.slice(0, Math.max(0, Math.ceil(((at - s.at) / 1000) * s.fps))) }));
    this.sentences.push({ at, fps: Number(p.fps), track: p.track as Sentence["track"] });
    if (this.sentences.length > 4) this.sentences.shift();
  }

  shapeAt(now: number): MouthShape {
    for (const s of this.sentences) {
      const f = ((now - s.at) / 1000) * s.fps;
      if (f < 0 || f >= s.track.length) continue;
      const a = s.track[Math.floor(f)] ?? REST_ROW;
      const b = s.track[Math.floor(f) + 1] ?? REST_ROW;
      const at = (i: number) => {
        const from = a[i] ?? REST_ROW[i] ?? 0;
        return (from + ((b[i] ?? REST_ROW[i] ?? 0) - from) * (f % 1)) / 100;
      };
      return { open: at(0), wide: at(1), closed: at(2), teeth: at(3) };
    }
    return REST;
  }
}
