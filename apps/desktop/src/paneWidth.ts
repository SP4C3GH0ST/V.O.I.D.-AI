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

/** Drag the edge of a pane: its right one, or the left one of a pane on the right. The width is remembered. */
export function usePaneWidth(key: string, initial: number, min: number, max: number, edge: "right" | "left" = "right") {
  const [width, setWidth] = useState(() => readWidth(key, initial, min, max));

  const onResizeStart = useCallback(
    (e: ReactPointerEvent<HTMLElement>) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const origin = e.clientX;
      const start = width;
      const sign = edge === "left" ? -1 : 1;
      // Frames would swallow the pointer on its way.
      document.body.classList.add("resizing");
      const move = (ev: PointerEvent) => {
        setWidth(clamp(start + sign * (ev.clientX - origin), min, max));
      };
      const up = (ev: PointerEvent) => {
        document.body.classList.remove("resizing");
        const next = clamp(start + sign * (ev.clientX - origin), min, max);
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
    [edge, key, max, min, width],
  );

  return { width, onResizeStart };
}
