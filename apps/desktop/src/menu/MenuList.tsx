import { Check, ChevronRight } from "lucide-react";
import { useEffect, useRef } from "react";
import type { Entry, Item } from "./items";

/** Which entry is lit, on every level that is open. */
export type Path = readonly number[];

function listAt(entries: readonly Entry[], path: Path): readonly Entry[] {
  let list = entries;
  for (const i of path.slice(0, -1)) list = list[i]?.items ?? [];
  return list;
}

/** Up, down, into and out of submenus. The text field that had the focus keeps it, so that Paste goes there. */
export function useMenuKeys(entries: readonly Entry[] | null, path: Path, setPath: (p: Path) => void, done: () => void, aside?: (by: number) => void): void {
  const now = useRef({ entries, path, setPath, done, aside });
  now.current = { entries, path, setPath, done, aside };
  const open = entries !== null;
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      const { entries, path, setPath, done, aside } = now.current;
      if (!entries) return;
      const list = listAt(entries, path);
      const at = path.at(-1) ?? -1;
      const usable = list.flatMap((item, i) => (item && !item.off ? [i] : []));
      const item = list[at];
      const move = (by: number) => {
        const from = usable.indexOf(at);
        const next = usable[from < 0 ? (by > 0 ? 0 : usable.length - 1) : (from + by + usable.length) % usable.length];
        if (next !== undefined) setPath([...path.slice(0, -1), next]);
      };
      const into = (sub: readonly Entry[]) => setPath([...path, sub.findIndex((x) => x && !x.off)]);
      if (e.key === "Escape") done();
      else if (e.key === "ArrowDown") move(1);
      else if (e.key === "ArrowUp") move(-1);
      else if (e.key === "ArrowRight") item?.items ? into(item.items) : aside?.(1);
      else if (e.key === "ArrowLeft") path.length > 1 ? setPath(path.slice(0, -1)) : aside?.(-1);
      else if (e.key === "Enter" || e.key === " ") {
        if (!item || item.off) return;
        if (item.items) into(item.items);
        else {
          done();
          item.run?.();
        }
      } else return;
      e.preventDefault();
      e.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open]);
}

export function MenuList({ entries, path, setPath, done, label, depth = 0 }: {
  entries: readonly Entry[];
  path: Path;
  setPath: (p: Path) => void;
  done: () => void;
  label: string;
  depth?: number;
}) {
  const lit = path[depth] ?? -1;
  const press = (item: Item, i: number) => {
    if (item.items) return setPath([...path.slice(0, depth), i]);
    done();
    item.run?.();
  };
  const marks = entries.some((e) => e && e.checked !== undefined);
  return (
    // Pressing a menu must not take the focus away from the text it works on.
    <ul role="menu" aria-label={label} className={marks ? "menu-list marks" : "menu-list"} onMouseDown={(e) => e.preventDefault()}>
      {entries.map((item, i) =>
        item === null ? (
          <li key={i} role="separator" className="menu-line" />
        ) : (
          <li key={i} role="none" onMouseEnter={() => setPath([...path.slice(0, depth), i])}>
            <button
              type="button"
              role={item.checked === undefined ? "menuitem" : "menuitemcheckbox"}
              aria-checked={item.checked}
              aria-haspopup={item.items ? "menu" : undefined}
              aria-expanded={item.items ? lit === i : undefined}
              className={lit === i ? "lit" : undefined}
              disabled={item.off}
              tabIndex={-1}
              onClick={() => press(item, i)}
            >
              {marks && <span className="menu-mark">{item.checked && <Check size={13} aria-hidden />}</span>}
              <span className="menu-label">{item.label}</span>
              {item.keys && <kbd>{item.keys}</kbd>}
              {item.items && <ChevronRight size={13} aria-hidden />}
            </button>
            {item.items && lit === i && !item.off && <MenuList entries={item.items} path={path} setPath={setPath} done={done} label={item.label} depth={depth + 1} />}
          </li>
        ),
      )}
    </ul>
  );
}
