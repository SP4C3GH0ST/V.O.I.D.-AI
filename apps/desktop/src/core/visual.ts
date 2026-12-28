import type { Palette } from "../settings";
import type { CoreStatus } from "./state";

export type RGB = readonly [number, number, number];

/** Animation targets per state. Values are blended per frame, so state changes never jump. */
export interface VisualTarget {
  colorA: RGB;
  colorB: RGB;
  /** Regions and routes in use. */
  hot: RGB;
  energy: number;
  timeScale: number;
  converge: number;
  pulse: number;
  brightness: number;
}

/** Pitch-black stage: one sharp accent per palette. */
const PALETTES: Record<Palette, { a: RGB; b: RGB; hot: RGB }> = {
  amber: { a: [0.92, 0.72, 0.05], b: [1.0, 0.88, 0.12], hot: [1.0, 0.95, 0.35] },
  cyan: { a: [0.05, 0.72, 0.82], b: [0.2, 0.92, 1.0], hot: [0.55, 0.98, 1.0] },
  red: { a: [0.78, 0.12, 0.16], b: [1.0, 0.28, 0.32], hot: [1.0, 0.55, 0.5] },
  green: { a: [0.12, 0.62, 0.38], b: [0.28, 0.92, 0.58], hot: [0.55, 1.0, 0.72] },
  blue: { a: [0.16, 0.42, 0.88], b: [0.38, 0.68, 1.0], hot: [0.62, 0.82, 1.0] },
  violet: { a: [0.52, 0.28, 0.82], b: [0.76, 0.52, 1.0], hot: [0.88, 0.72, 1.0] },
  orange: { a: [0.88, 0.38, 0.08], b: [1.0, 0.58, 0.18], hot: [1.0, 0.78, 0.4] },
};

export const PALETTE_HEX: Record<Palette, { accent: string; deep: string; bright: string }> = {
  amber: { accent: "#ffe014", deep: "#2a2208", bright: "#fff28a" },
  cyan: { accent: "#2ee6ff", deep: "#062228", bright: "#b8f7ff" },
  red: { accent: "#ff3b4a", deep: "#2a080c", bright: "#ffb0b6" },
  green: { accent: "#3ddc97", deep: "#082016", bright: "#b6f5d6" },
  blue: { accent: "#4da3ff", deep: "#081428", bright: "#c5e0ff" },
  violet: { accent: "#c084fc", deep: "#1a0c28", bright: "#ead4ff" },
  orange: { accent: "#ff8a3d", deep: "#2a1408", bright: "#ffd0a8" },
};
const ERROR: { a: RGB; b: RGB } = { a: [0.42, 0.07, 0.1], b: [0.85, 0.36, 0.36] };
const GREY: { a: RGB; b: RGB } = { a: [0.22, 0.24, 0.28], b: [0.5, 0.53, 0.58] };

function mix(x: RGB, y: RGB, t: number): RGB {
  return [x[0] + (y[0] - x[0]) * t, x[1] + (y[1] - x[1]) * t, x[2] + (y[2] - x[2]) * t];
}

export function visualTarget(status: CoreStatus, palette: Palette, intensity: number): VisualTarget {
  const p = PALETTES[palette];
  const base = { colorA: p.a, colorB: p.b, hot: p.hot, converge: 0, pulse: 0 };
  let t: VisualTarget;
  switch (status) {
    case "idle":
      t = { ...base, energy: 0.35, timeScale: 0.6, brightness: 0.75 };
      break;
    case "planning":
      t = { ...base, energy: 0.55, timeScale: 0.9, converge: 0.7, brightness: 0.85 };
      break;
    case "approval":
      t = {
        ...base,
        colorA: [0.72, 0.4, 0.05],
        colorB: [1.0, 0.8, 0.4],
        hot: [1.0, 0.85, 0.5],
        energy: 0.3,
        timeScale: 0.35,
        converge: 0.35,
        brightness: 0.85,
      };
      break;
    case "listening":
      t = { ...base, energy: 0.7, timeScale: 0.85, converge: 0.2, pulse: 0.35, brightness: 0.95 };
      break;
    case "speaking":
      t = { ...base, energy: 0.85, timeScale: 1.1, pulse: 0.6, brightness: 1.0 };
      break;
    case "executing":
      t = { ...base, energy: 1.0, timeScale: 1.3, pulse: 1.0, brightness: 1.0 };
      break;
    case "error":
      t = { ...base, colorA: ERROR.a, colorB: ERROR.b, hot: ERROR.b, energy: 0.3, timeScale: 0.5, brightness: 0.7 };
      break;
    case "stopped":
      t = { ...base, colorA: mix(p.a, GREY.a, 0.6), colorB: mix(p.b, GREY.b, 0.6), hot: GREY.b, energy: 0.12, timeScale: 0.04, brightness: 0.45 };
      break;
    case "disconnected":
      t = { ...base, colorA: GREY.a, colorB: GREY.b, hot: GREY.b, energy: 0.15, timeScale: 0.25, brightness: 0.4 };
      break;
  }
  const gain = 0.18 + 0.82 * intensity;
  return {
    ...t,
    energy: Math.min(1, t.energy * (0.35 + 0.65 * intensity)),
    pulse: t.pulse * intensity,
    brightness: t.brightness * gain,
  };
}

/** Stable per-run hue offset and orbit, so each run keeps its own satellite. */
export function runSeed(id: string): number {
  let h = 2166136261;
  for (let i = 0; i < id.length; i++) {
    h ^= id.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0) / 4294967295;
}

export function satelliteColor(id: string): string {
  return `hsl(${Math.round(160 + runSeed(id) * 120)}, 85%, 65%)`;
}

/** Frame-time statistics over a window of frame intervals (milliseconds). */
export interface FrameStats {
  frames: number;
  avgFps: number;
  p50Ms: number;
  p95Ms: number;
  particles: number;
  quality: number;
}

export function summarizeFrames(intervals: readonly number[], particles: number, quality: number): FrameStats | null {
  if (intervals.length < 2) return null;
  const s = [...intervals].sort((a, b) => a - b);
  const q = (p: number) => s[Math.min(s.length - 1, Math.floor(p * s.length))] ?? 0;
  const mean = s.reduce((a, b) => a + b, 0) / s.length;
  return {
    frames: s.length,
    avgFps: Math.round((1000 / mean) * 10) / 10,
    p50Ms: Math.round(q(0.5) * 10) / 10,
    p95Ms: Math.round(q(0.95) * 10) / 10,
    particles,
    quality: Math.round(quality * 100) / 100,
  };
}

/**
 * Adaptive particle quality. Drops quickly when frames miss the budget; climbs back slowly and never above a
 * level that recently failed, so it does not oscillate.
 */
export class QualityGovernor {
  quality = 1;
  private ceiling = 1;
  private ceilingUntil = 0;
  private goodWindows = 0;

  constructor(
    private readonly min = 0.2,
    private readonly holdMs = 30_000,
  ) {}

  update(avgIntervalMs: number, budgetMs: number, maxQuality: number, now: number): number {
    if (now > this.ceilingUntil) this.ceiling = 1;
    const limit = Math.min(maxQuality, this.ceiling);
    if (avgIntervalMs > budgetMs * 1.3 && this.quality > this.min) {
      this.ceiling = this.quality;
      this.ceilingUntil = now + this.holdMs;
      this.quality = Math.max(this.min, this.quality * 0.7);
      this.goodWindows = 0;
    } else if (avgIntervalMs <= budgetMs * 1.08) {
      this.goodWindows += 1;
      if (this.goodWindows >= 3 && this.quality < limit) {
        this.quality = Math.min(limit, this.quality * 1.15);
        this.goodWindows = 0;
      }
    } else {
      this.goodWindows = 0;
    }
    this.quality = Math.min(this.quality, limit);
    return this.quality;
  }
}
