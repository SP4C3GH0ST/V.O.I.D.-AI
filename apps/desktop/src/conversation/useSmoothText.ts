import { useEffect, useRef, useState } from "react";

const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * Text that arrives in bursts, shown at an even pace. It stays a fraction of a second behind the model and is
 * complete at once when the reply was already finished, when the window is hidden, or when motion is unwanted.
 */
export function useSmoothText(text: string, live: boolean): { shown: string; typing: boolean } {
  const [length, setLength] = useState(live ? 0 : text.length);
  const wasLive = useRef(live);
  if (live) wasLive.current = true;
  const target = useRef(text);
  // A finished answer can replace what was typed so far; keep only the part that is still the same.
  const kept = text.startsWith(target.current.slice(0, length)) ? length : samePrefix(text, target.current, length);
  target.current = text;
  const at = !wasLive.current || calm() ? text.length : Math.min(kept, text.length);
  const position = useRef(at);
  position.current = at;

  const behind = at < text.length;
  useEffect(() => {
    if (!behind) {
      setLength(position.current);
      return;
    }
    if (document.hidden) {
      setLength(target.current.length);
      return;
    }
    let frame = 0;
    let last = performance.now();
    const step = (now: number) => {
      const missing = target.current.length - position.current;
      if (missing <= 0) return;
      // About a sixth of a second behind; never slower than 90 characters a second.
      const chars = Math.max(((now - last) / 1000) * 90, (missing * (now - last)) / 160);
      if (chars >= 1) {
        last = now;
        position.current = Math.min(target.current.length, position.current + Math.floor(chars));
        setLength(position.current);
      }
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    // A window behind others gets no frames; show everything instead of standing still.
    const hidden = () => document.hidden && setLength(target.current.length);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener("visibilitychange", hidden);
    };
  }, [behind]);

  return { shown: behind ? text.slice(0, at) : text, typing: behind };
}

function samePrefix(a: string, b: string, most: number): number {
  let i = 0;
  while (i < most && i < a.length && a[i] === b[i]) i++;
  return i;
}
