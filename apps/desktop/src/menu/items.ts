/** What stands in a menu: the bar on top, the menus of a right click, and the list of all commands. */

export interface Item {
  label: string;
  /** As it is written in the menu, such as "Ctrl+Shift+F". Pressing it anywhere does the same. */
  keys?: string;
  /** The key is dealt with elsewhere, such as Ctrl+C by the text field itself. It is only shown here. */
  shown?: boolean;
  run?: () => void;
  checked?: boolean;
  off?: boolean;
  items?: readonly Entry[];
}
/** null draws a line. */
export type Entry = Item | null;
export interface Menu {
  label: string;
  items: readonly Entry[];
}

const NAMES: Record<string, string> = {
  Backquote: "`", Equal: "=", Minus: "-", Digit0: "0", Slash: "/", Backslash: "\\", ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right",
};

/** The pressed keys, written the way menus write them. */
export function combo(e: Pick<KeyboardEvent, "ctrlKey" | "shiftKey" | "altKey" | "key" | "code">): string {
  // Letters by what they type, so that every keyboard layout works; signs by their place, because Shift changes them.
  const key = NAMES[e.code] ?? (e.key.length === 1 ? e.key.toUpperCase() : e.key);
  return `${e.ctrlKey ? "Ctrl+" : ""}${e.shiftKey ? "Shift+" : ""}${e.altKey ? "Alt+" : ""}${key}`;
}

export function* everyItem(entries: readonly Entry[], under = ""): Generator<{ name: string; item: Item }> {
  for (const item of entries) {
    if (!item) continue;
    const name = under ? `${under}: ${item.label}` : item.label;
    if (item.items) yield* everyItem(item.items, name);
    else yield { name, item };
  }
}

/** How well `query` fits: its letters in order, better at the start of words and close together. 0 is no match. */
export function fits(query: string, text: string): number {
  const q = query.toLowerCase().replace(/\s+/g, "");
  const t = text.toLowerCase();
  if (!q) return 1;
  const whole = t.lastIndexOf(q);
  if (whole >= 0) return 1_000 + (whole === 0 || /[\s/._:-]/.test(t[whole - 1] ?? "") ? 500 : 0) - t.length;
  let score = 1;
  let at = -1;
  for (const letter of q) {
    const next = t.indexOf(letter, at + 1);
    if (next < 0) return 0;
    score += next === at + 1 ? 8 : /[\s/._:-]/.test(t[next - 1] ?? " ") ? 6 : 1;
    at = next;
  }
  return Math.max(1, score * 4 - Math.floor(t.length / 8));
}
