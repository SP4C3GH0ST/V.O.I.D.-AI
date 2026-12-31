import type { GreetingOut } from "@void/contracts";
import { useEffect, useRef, useState } from "react";

const PARTS: readonly [number, string][] = [
  [5, "tonight"],
  [12, "this morning"],
  [17, "this afternoon"],
  [21, "this evening"],
  [24, "tonight"],
];
const FRESH_MS = 20 * 60_000;

/** Shown until V.O.I.D. itself answers, which also knows what the owner likes to be called. */
export function headingAt(now: Date): string {
  return `What's on your mind ${PARTS.find(([until]) => now.getHours() < until)?.[1]}?`;
}

/** The opening words of an empty chat. They stay the same while the owner moves around, and follow the day. */
export function useGreeting(wanted: boolean): GreetingOut {
  const [greeting, setGreeting] = useState<GreetingOut>(() => ({ heading: headingAt(new Date()), hello: "", line: "" }));
  const at = useRef(0);
  const shown = useRef("");
  useEffect(() => {
    if (!wanted) return;
    let current = true;
    const refresh = () => {
      const part = headingAt(new Date());
      if (part === shown.current && Date.now() - at.current < FRESH_MS) return;
      void window.void.greeting().then((r) => {
        if (!current || !r.ok) return;
        at.current = Date.now();
        shown.current = part;
        setGreeting(r.value);
      });
    };
    refresh();
    const timer = setInterval(refresh, 60_000);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [wanted]);
  return greeting;
}
