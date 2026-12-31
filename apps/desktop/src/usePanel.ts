import { useEffect, useRef, type RefObject } from "react";
import { panel } from "./panels";
import { useStore } from "./store";

/** One drop-down of the top bar: open or not, and closed by Escape or a click elsewhere. */
export function usePanel(name: "bell" | "inbox"): { root: RefObject<HTMLDivElement | null>; open: boolean; toggle: () => void } {
  const root = useRef<HTMLDivElement>(null);
  const open = useStore(panel) === name;
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => {
      const at = e.target as Element;
      if (!root.current?.contains(at) && !at.closest("[data-panel-button]")) panel.set((p) => (p === name ? null : p));
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") panel.set((p) => (p === name ? null : p));
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", key);
    };
  }, [name, open]);
  return { root, open, toggle: () => panel.set((p) => (p === name ? null : name)) };
}
