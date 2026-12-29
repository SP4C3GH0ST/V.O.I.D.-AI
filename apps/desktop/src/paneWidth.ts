import { useCallback, useState, type PointerEvent as ReactPointerEvent } from "react";

function clamp(n: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, n));
}

function readWidth(key: string, initial: number, min: number, max: number): number {
  try {
    const raw = localStorage.getItem(key);
    if (raw == null || raw === "") return initial;
    const n = Number(raw);
    return Number.isFinite(n) && n >= min ? clamp(n, min, max) : initial;
  } catch {
    return initial;
  }
}

/** Drag the right edge of a side menu. Width is remembered for the next launch. */
export function usePaneWidth(key: string, initial: number, min: number, max: number) {
  const [width, setWidth] = useState(() => readWidth(key, initial, min, max));

  const onResizeStart = useCallback(
    (e: ReactPointerEvent<HTMLElement>) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const origin = e.clientX;
      const start = width;
      const move = (ev: PointerEvent) => {
        setWidth(clamp(start + (ev.clientX - origin), min, max));
      };
      const up = (ev: PointerEvent) => {
        const next = clamp(start + (ev.clientX - origin), min, max);
        setWidth(next);
        try {
          localStorage.setItem(key, String(next));
        } catch {
          /* ignore quota / private mode */
        }
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    },
    [key, max, min, width],
  );

  return { width, onResizeStart };
}
