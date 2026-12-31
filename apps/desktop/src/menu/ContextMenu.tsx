import { useLayoutEffect, useRef, useState, type MouseEvent } from "react";
import { createPortal } from "react-dom";
import { createStore, useStore } from "../store";
import type { Entry } from "./items";
import { MenuList, useMenuKeys, type Path } from "./MenuList";

const shown = createStore<{ x: number; y: number; items: readonly Entry[]; label: string } | null>(null);
const close = () => shown.set(null);

/** Opens a menu at the pointer, or below the button that was pressed. */
export function openMenuAt(e: MouseEvent, items: readonly Entry[], label: string): void {
  e.preventDefault();
  e.stopPropagation();
  const under = e.type === "click" ? e.currentTarget.getBoundingClientRect() : null;
  shown.set({ x: under ? under.left : e.clientX, y: under ? under.bottom + 4 : e.clientY, items, label });
}

/** Drawn once for the whole window. */
export function ContextMenu() {
  const menu = useStore(shown);
  const [path, setPath] = useState<Path>([]);
  const box = useRef<HTMLDivElement>(null);
  useMenuKeys(menu?.items ?? null, path, setPath, close);
  useLayoutEffect(() => {
    setPath([]);
    const el = box.current;
    if (!menu || !el) return;
    // Never past the edge of the window.
    const size = el.getBoundingClientRect();
    const x = Math.max(8, Math.min(menu.x, innerWidth - size.width - 8));
    el.style.left = `${x}px`;
    el.style.top = `${Math.max(8, Math.min(menu.y, innerHeight - size.height - 8))}px`;
    el.classList.toggle("flip", x + size.width * 2 > innerWidth);
    const away = (e: Event) => {
      if (!(e.target instanceof Node && el.contains(e.target))) close();
    };
    window.addEventListener("pointerdown", away, true);
    window.addEventListener("wheel", away, true);
    window.addEventListener("blur", close);
    return () => {
      window.removeEventListener("pointerdown", away, true);
      window.removeEventListener("wheel", away, true);
      window.removeEventListener("blur", close);
    };
  }, [menu]);
  if (!menu) return null;
  return createPortal(
    <div ref={box} className="context-menu">
      <MenuList entries={menu.items} path={path} setPath={setPath} done={close} label={menu.label} />
    </div>,
    document.body,
  );
}
