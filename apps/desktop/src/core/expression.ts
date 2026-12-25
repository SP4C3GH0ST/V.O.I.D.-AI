import type { MouthShape } from "./mouth";

/** How the face holds itself, apart from the mouth. */
export interface Mood {
  smile: number;
  /** Above 0 raised and open, below 0 drawn together. */
  brow: number;
  squint: number;
}

const clamp = (x: number) => Math.min(1, Math.max(0, x));

/**
 * Strength of each expression shape for lipsync + emotion.
 * Jaw stays shallow so the sealed oral cavity never opens into a black hole.
 */
export function shapeWeights(m: MouthShape, mood: Mood, blink: number, up: number, right: number): Record<string, number> {
  const free = 1 - m.closed;
  const open = m.open * free * (1 - 0.75 * m.teeth);
  const round = clamp((0.5 - m.wide) * 2) * (1 - m.teeth);
  const spread = clamp((m.wide - 0.5) * 2);
  const talking = clamp(open * 3 + m.closed + m.teeth);
  // Readable lips/jaw on the shaded face — sealed (no teeth), clear mouth motion.
  const jaw = Math.min(0.38, 0.48 * open + 0.07 * m.teeth);
  return {
    jawOpen: jaw,
    funnel: 0.7 * round * clamp(0.35 + open),
    pucker: 0.72 * round * (1 - 0.45 * open),
    stretch: 0.48 * spread * clamp(open * 2.2),
    smile: mood.smile * (1 - 0.35 * round) + 0.22 * spread * open,
    upperUp: 0.28 * open * (1 - round) + 0.14 * m.teeth,
    lowerDown: 0.36 * open * (1 - round),
    rollLower: 0.5 * m.teeth + 0.28 * m.closed,
    rollUpper: 0.22 * m.closed,
    press: 0.45 * m.closed,
    dimple: 0.12 * spread * talking + mood.smile * 0.1,
    browInnerUp: clamp(mood.brow) * 0.58,
    browOuterUp: clamp(mood.brow) * 0.42,
    browDown: clamp(-mood.brow) * 0.52,
    cheekSquint: mood.smile * 0.55,
    squint: clamp(mood.squint + mood.smile * 0.28),
    wide: clamp(mood.brow) * 0.22,
    blink: clamp(blink * 1.05),
    lookUp: clamp(up * 1.85) * (1 - blink),
    lookDown: clamp(-up * 1.85) * (1 - blink),
    lookRight: clamp(right * 1.45) * 0.75,
    lookLeft: clamp(-right * 1.45) * 0.75,
  };
}
