import { useEffect, useRef } from "react";

/** Draws at the capped rate while visible; nothing renders while hidden, minimized or `paused`. */
export function usePacedFrames(fps: number, paused: boolean, invalidate: () => void, onVisible?: () => void): void {
  const visible = useRef(onVisible);
  visible.current = onVisible;
  useEffect(() => {
    if (paused) return;
    let raf = 0;
    let last = 0;
    const tick = (now: number) => {
      raf = requestAnimationFrame(tick);
      if (document.hidden) return;
      if (now - last >= 1000 / fps - 1) {
        last = now;
        invalidate();
      }
    };
    raf = requestAnimationFrame(tick);
    const changed = () => visible.current?.();
    document.addEventListener("visibilitychange", changed);
    return () => {
      cancelAnimationFrame(raf);
      document.removeEventListener("visibilitychange", changed);
    };
  }, [fps, paused, invalidate]);
}
