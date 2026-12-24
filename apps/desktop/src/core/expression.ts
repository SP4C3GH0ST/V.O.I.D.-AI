import type { MouthShape } from "./mouth";

/** How the face holds itself, apart from the mouth. */
export interface Mood {
  smile: number;
  /** Above 0 raised and open, below 0 drawn together. */
  brow: number;
  squint: number;
}

const clamp = (x: number) => Math.min(1, Math.max(0, x));

/** Strength of each expression shape of the head for a mouth shape, a mood, eyelids and a gaze (in radians). */
export function shapeWeights(m: MouthShape, mood: Mood, blink: number, up: number, right: number): Record<string, number> {
  const free = 1 - m.closed;
  const open = m.open * free * (1 - 0.75 * m.teeth);
  const round = clamp((0.5 - m.wide) * 2) * (1 - m.teeth);
  const spread = clamp((m.wide - 0.5) * 2);
  const talking = clamp(open * 3 + m.closed + m.teeth);
  return {
    jawOpen: 0.44 * open + 0.07 * m.teeth,
    funnel: 0.55 * round * clamp(0.35 + open),
    pucker: 0.6 * round * (1 - 0.5 * open),
    stretch: 0.3 * spread * clamp(open * 2),
    smile: mood.smile * (1 - 0.4 * round) + 0.12 * spread * open,
    upperUp: 0.18 * open * (1 - round) + 0.22 * m.teeth,
    lowerDown: 0.34 * open * (1 - round),
    rollLower: 0.55 * m.teeth + 0.24 * m.closed,
    rollUpper: 0.2 * m.closed,
    press: 0.4 * m.closed,
    dimple: 0.08 * spread * talking,
    browInnerUp: clamp(mood.brow) * 0.55,
    browOuterUp: clamp(mood.brow) * 0.4,
    browDown: clamp(-mood.brow) * 0.5,
    cheekSquint: mood.smile * 0.5,
    squint: clamp(mood.squint + mood.smile * 0.25),
    wide: clamp(mood.brow) * 0.15,
    blink: clamp(blink),
    // Lids travel with the eyes.
    lookUp: clamp(up * 1.6) * (1 - blink),
    lookDown: clamp(-up * 1.6) * (1 - blink),
    lookRight: clamp(right * 1.3) * 0.7,
    lookLeft: clamp(-right * 1.3) * 0.7,
  };
}
