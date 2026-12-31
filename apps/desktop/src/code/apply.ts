/** Turning what the model wrote into the new text of a file. */

export interface Applied {
  text: string;
  /** How many of the given pieces were not found in the file. */
  missed: number;
}

const PIECE = /^<{5,} ?SEARCH[^\n]*\n([\s\S]*?)^={5,}[^\n]*\n([\s\S]*?)^>{5,} ?REPLACE[^\n]*$/gm;

/** A block is a whole file, or pieces of one: the old lines and what replaces them. */
export function applyBlock(old: string, block: string): Applied {
  const text = block.replace(/\r\n/g, "\n");
  const pieces = [...text.matchAll(PIECE)];
  if (pieces.length === 0) return { text: text.endsWith("\n") || !text ? text : `${text}\n`, missed: 0 };
  let made = old.replace(/\r\n/g, "\n");
  let missed = 0;
  for (const [, search = "", replacement = ""] of pieces) {
    const next = replaceOnce(made, search, replacement);
    if (next === null) missed += 1;
    else made = next;
  }
  return { text: made, missed };
}

function replaceOnce(text: string, search: string, replacement: string): string | null {
  if (!search.trim()) return text.trim() ? null : replacement;
  const at = text.indexOf(search);
  if (at === 0 || (at > 0 && text[at - 1] === "\n")) return text.slice(0, at) + replacement + text.slice(at + search.length);
  // Small models get the spaces at the ends of lines, or the depth, slightly wrong.
  const lines = text.split("\n");
  const wanted = search.replace(/\n$/, "").split("\n");
  const same = (from: number, clean: (line: string) => string) => wanted.every((w, i) => clean(lines[from + i] ?? "\0") === clean(w));
  for (const clean of [(l: string) => l.trimEnd(), (l: string) => l.trim()]) {
    const found = lines.findIndex((_, i) => i + wanted.length <= lines.length && same(i, clean));
    if (found < 0) continue;
    const depth = (line: string | undefined) => /^\s*/.exec(line ?? "")?.[0] ?? "";
    const has = depth(lines[found]);
    const given = depth(wanted[0]);
    const fresh = replacement.replace(/\n$/, "").split("\n");
    const moved = has === given ? fresh : fresh.map((l) => (l.trim() ? has + (l.startsWith(given) ? l.slice(given.length) : l.trimStart()) : l));
    return [...lines.slice(0, found), ...(replacement ? moved : []), ...lines.slice(found + wanted.length)].join("\n");
  }
  return null;
}

/** `js title=src/app.js`, `js src/app.js` or `css:style.css`: the file a block is for, if it says so. */
export function blockFile(language: string, meta: string): string | null {
  const named = /(?:title|file|path|filename)\s*=\s*["']?([^"'\s]+(?:\s[^"'=\s]+\.\w+)?)["']?/i.exec(meta)?.[1];
  const bare = /^["']?((?:[\w.@()-]+[/\\])*[\w.@()-]+\.\w{1,12})["']?$/.exec(meta.trim())?.[1];
  const joined = /^[\w+#-]+:((?:[\w.@()-]+[/\\])*[\w.@()-]+\.\w{1,12})$/.exec(language)?.[1];
  const found = named ?? bare ?? joined;
  if (!found) return null;
  const path = found.replaceAll("\\", "/").replace(/^\.\//, "").replace(/^\/+/, "");
  return path.split("/").includes("..") ? null : path;
}

/** Small models put the name on the line below the fence. It belongs behind the language, not into the file. */
export function namesUp(answer: string): string {
  return answer.replace(/^([ \t]*(?:`{3,}|~{3,})[\w+#-]*)[ \t]*\r?\n[ \t]*(?:#|\/\/|<!--|\/\*)?[ \t]*title\s*=\s*["']?([^"'\s]+\.\w{1,12})["']?[ \t]*(?:-->|\*\/)?[ \t]*$/gm, "$1 title=$2");
}

/** Every named block of an answer, in order. */
export function filesIn(answer: string): { path: string; text: string }[] {
  const found: { path: string; text: string }[] = [];
  for (const [, , language = "", meta = "", text = ""] of namesUp(answer.replace(/\r\n/g, "\n")).matchAll(/^(`{3,}|~{3,})([^\s`]*)[ \t]*([^\n`]*)\n([\s\S]*?)^\1[ \t]*$/gm)) {
    const path = blockFile(language, meta);
    if (path) found.push({ path, text });
  }
  return found;
}
