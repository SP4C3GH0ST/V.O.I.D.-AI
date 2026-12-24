import type { VoidEvent } from "@void/contracts";

export interface MouthShape {
  /** 0 closed, 1 fully open. */
  open: number;
  /** 0 rounded (oo), 1 spread (ee). */
  wide: number;
}

export const REST: MouthShape = { open: 0, wide: 0.5 };

interface Sentence {
  at: number;
  fps: number;
  track: readonly (readonly [number, number])[];
}

/** Mouth shapes the API measured from the speech it is playing, looked up by wall-clock time. */
export class MouthTrack {
  private sentences: Sentence[] = [];

  accept(e: VoidEvent): void {
    const p = e.payload as Record<string, unknown>;
    if (e.type === "voice.state_changed" && p.state !== "speaking") this.sentences = [];
    if (e.type !== "voice.mouth" || !Array.isArray(p.track)) return;
    this.sentences.push({ at: Number(p.at_ms), fps: Number(p.fps), track: p.track as Sentence["track"] });
    if (this.sentences.length > 4) this.sentences.shift();
  }

  shapeAt(now: number): MouthShape {
    for (const s of this.sentences) {
      const f = ((now - s.at) / 1000) * s.fps;
      if (f < 0 || f >= s.track.length) continue;
      const a = s.track[Math.floor(f)] ?? [0, 50];
      const b = s.track[Math.floor(f) + 1] ?? [0, 50];
      const t = f % 1;
      return { open: (a[0] + (b[0] - a[0]) * t) / 100, wide: (a[1] + (b[1] - a[1]) * t) / 100 };
    }
    return REST;
  }
}
