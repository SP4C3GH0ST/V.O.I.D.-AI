import { useCallback, useEffect, useState } from "react";

export const PALETTES = ["amber", "cyan", "red", "green", "blue", "violet", "orange"] as const;
export type Palette = (typeof PALETTES)[number];

export const PALETTE_LABELS: Record<Palette, string> = {
  amber: "Amber",
  cyan: "Cyan",
  red: "Red",
  green: "Green",
  blue: "Blue",
  violet: "Violet",
  orange: "Orange",
};

/** Appearance preferences. Stored in the renderer's local storage; they contain no personal data. */
export interface Appearance {
  enable3d: boolean;
  /** What the 3D tile shows. */
  display: "brain" | "face";
  motion: "system" | "reduced" | "full";
  fps: 30 | 60;
  lowPowerDuringRuns: boolean;
  palette: Palette;
  intensity: number;
}

export const DEFAULT_APPEARANCE: Appearance = {
  enable3d: true,
  display: "brain",
  motion: "system",
  fps: 30,
  lowPowerDuringRuns: true,
  palette: "amber",
  intensity: 0.8,
};

const KEY = "void.appearance.v2";

function isPalette(value: unknown): value is Palette {
  return typeof value === "string" && (PALETTES as readonly string[]).includes(value);
}

export function parseAppearance(raw: string | null): Appearance {
  if (!raw) return DEFAULT_APPEARANCE;
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return DEFAULT_APPEARANCE;
  }
  const v = (value ?? {}) as Partial<Record<keyof Appearance, unknown>>;
  const d = DEFAULT_APPEARANCE;
  return {
    enable3d: typeof v.enable3d === "boolean" ? v.enable3d : d.enable3d,
    display: v.display === "face" || v.display === "brain" ? v.display : d.display,
    motion: v.motion === "reduced" || v.motion === "full" || v.motion === "system" ? v.motion : d.motion,
    fps: v.fps === 60 ? 60 : v.fps === 30 ? 30 : d.fps,
    lowPowerDuringRuns: typeof v.lowPowerDuringRuns === "boolean" ? v.lowPowerDuringRuns : d.lowPowerDuringRuns,
    palette: isPalette(v.palette) ? v.palette : d.palette,
    intensity:
      typeof v.intensity === "number" && Number.isFinite(v.intensity)
        ? Math.min(1, Math.max(0.2, v.intensity))
        : d.intensity,
  };
}

/** Shared across the main window and the ambient orb: both read the same storage and hear `storage` events. */
export function useAppearance(): [Appearance, (patch: Partial<Appearance>) => void] {
  const [value, setValue] = useState(() => parseAppearance(localStorage.getItem(KEY)));
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === KEY) setValue(parseAppearance(e.newValue));
    };
    addEventListener("storage", onStorage);
    return () => removeEventListener("storage", onStorage);
  }, []);
  const update = useCallback((patch: Partial<Appearance>) => {
    setValue((cur) => {
      const next = parseAppearance(JSON.stringify({ ...cur, ...patch }));
      localStorage.setItem(KEY, JSON.stringify(next));
      return next;
    });
  }, []);
  return [value, update];
}

export function usePrefersReducedMotion(): boolean {
  const query = "(prefers-reduced-motion: reduce)";
  const [reduced, setReduced] = useState(() => matchMedia(query).matches);
  useEffect(() => {
    const mq = matchMedia(query);
    const onChange = () => setReduced(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return reduced;
}

export function motionReduced(a: Appearance, systemPrefersReduced: boolean): boolean {
  return a.motion === "reduced" || (a.motion === "system" && systemPrefersReduced);
}
