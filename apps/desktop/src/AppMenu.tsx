import { useEffect, useMemo, useRef, useState } from "react";
import { beside, code, workbench } from "./code/state";
import { terminals } from "./code/terminals";
import { set } from "./code/workbench";
import type { CodeFolder, ShellChoice } from "../electron/bridge";
import { combo, everyItem } from "./menu/items";
import { MenuList, useMenuKeys, type Path } from "./menu/MenuList";
import { menusOf, type Shell } from "./menu/menus";
import { Picker } from "./menu/Picker";
import { useStore } from "./store";

/** The keys a program in the terminal needs for itself. */
const FOR_THE_SHELL = /^Ctrl\+[A-Z/\\]$|^Alt\+|^F\d+$/;

/** File, Edit, Selection, View, Go, Run and Terminal. Every key written in them works from anywhere in the window. */
export function AppMenu(props: Omit<Shell, "recent" | "shells">) {
  const [open, setOpen] = useState<number | null>(null);
  const [path, setPath] = useState<Path>([]);
  const [recent, setRecent] = useState<readonly CodeFolder[]>([]);
  const [shells, setShells] = useState<readonly ShellChoice[]>([]);
  const bar = useRef<HTMLElement>(null);
  const { asking } = useStore(code);
  // The menus are read from these, so they are drawn again when one of them changes.
  useStore(workbench);
  useStore(beside);
  useStore(terminals.state);
  const menus = menusOf({ ...props, recent, shells });
  const latest = useRef(menus);
  latest.current = menus;

  const load = () => {
    void window.void.code.recent().then((r) => r.ok && setRecent(r.value));
    void window.void.code.shells().then((r) => r.ok && setShells(r.value));
  };
  useEffect(load, []);
  const close = () => {
    setOpen(null);
    setPath([]);
  };
  const show = (i: number) => {
    if (open === null) load();
    setOpen(i);
    setPath([]);
  };
  useMenuKeys(open === null ? null : (menus[open]?.items ?? null), path, setPath, close, (by) => show(((open ?? 0) + by + menus.length) % menus.length));

  useEffect(() => {
    if (open === null) return;
    const away = (e: Event) => {
      if (!(e.target instanceof Node && bar.current?.contains(e.target))) close();
    };
    window.addEventListener("pointerdown", away, true);
    window.addEventListener("blur", close);
    return () => {
      window.removeEventListener("pointerdown", away, true);
      window.removeEventListener("blur", close);
    };
  }, [open]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.repeat && !(e.ctrlKey && e.key === "Tab")) return;
      if (!e.ctrlKey && !e.altKey && !/^F\d+$/.test(e.key)) return;
      // AltGr types letters on many keyboards.
      if (e.getModifierState("AltGraph")) return;
      const pressed = combo(e);
      if (e.target instanceof Element && e.target.closest(".xterm") && FOR_THE_SHELL.test(pressed) && pressed !== "Ctrl+`") return;
      for (const menu of latest.current)
        for (const { item } of everyItem(menu.items)) {
          if (item.keys !== pressed || item.shown || item.off) continue;
          e.preventDefault();
          e.stopPropagation();
          item.run?.();
          return;
        }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  const wanted = asking === "command";
  const commands = useMemo(
    () =>
      wanted
        ? latest.current.flatMap((m) =>
            [...everyItem(m.items, m.label)]
              .filter(({ item }) => !item.off && item.label !== "All commands…")
              .map(({ name, item }, i) => ({ id: `${m.label}.${i}`, label: name, hint: item.keys ?? "", run: () => item.run?.() })),
          )
        : [],
    [wanted],
  );

  return (
    <nav ref={bar} className="app-menu" role="menubar" aria-label="Application">
      {menus.map((menu, i) => (
        <div key={menu.label} className="app-menu-item">
          <button
            type="button"
            role="menuitem"
            aria-haspopup="menu"
            aria-expanded={open === i}
            className={open === i ? "on" : undefined}
            // What is being written in keeps the focus, so that Paste goes there.
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => (open === i ? close() : show(i))}
            onMouseEnter={() => open !== null && open !== i && show(i)}
          >
            {menu.label}
          </button>
          {open === i && <MenuList entries={menu.items} path={path} setPath={setPath} done={close} label={menu.label} />}
        </div>
      ))}
      {wanted && <Picker label="All commands" placeholder="What do you want to do?" choices={commands} empty="No command with this name." onClose={() => set({ asking: null })} />}
    </nav>
  );
}
