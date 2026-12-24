import { Check, Copy, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

/** Copies through the main process and shows whether it worked. */
export function CopyButton({ text, label, className = "icon-btn" }: { text: () => string; label: string; className?: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => void (timer.current && clearTimeout(timer.current)), []);

  const copy = async () => {
    const r = await window.void.copyText(text());
    setState(r.ok ? "done" : "failed");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setState("idle"), 1600);
  };
  const Icon = state === "done" ? Check : state === "failed" ? X : Copy;
  return (
    <button type="button" className={className} aria-label={label} title={label} onClick={() => void copy()}>
      <Icon size={15} aria-hidden />
      <span className="sr-only" role="status">
        {state === "done" ? "Copied" : state === "failed" ? "Copy failed" : ""}
      </span>
    </button>
  );
}
