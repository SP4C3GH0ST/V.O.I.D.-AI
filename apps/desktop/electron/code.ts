import { BrowserWindow, dialog, shell } from "electron";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type { CodeEntry, CodeFile, CodeFolder, CodeHit, CodeKind, CodeMade, CodeOpened } from "./bridge";
import { InvalidInput } from "./validate";

/**
 * The folders that are open in Code. Every path from the window is a folder id and a path below it, so the window
 * reaches only what the owner opened: V.O.I.D.'s workspace, and folders chosen in Windows' own dialog.
 */

const MAX_RECENT = 12;
const MAX_TEXT = 4_000_000;
const MAX_FOUND = 8_000;
const MAX_HITS = 400;
const MAX_MADE = 12;
/** Shown in the tree, but never searched through: they hold thousands of files nobody wrote by hand. */
const HEAVY = new Set(["node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", "target", ".next", ".cache", ".idea", ".vs", "bin", "obj"]);
const HIDDEN = new Set([".git", "desktop.ini", "Thumbs.db", ".DS_Store", "$RECYCLE.BIN", "System Volume Information"]);
/** Where V.O.I.D. puts single files of every subject. In all other folders the files belong together. */
const MIXED = new Set(["documents", "notes", "spreadsheets", "presentations", "artifacts", "inbox", "screenshots", "shots", "data", "work", ".scratch", "projects"]);
const RELATED = /\.(html?|css|js|mjs|cjs|ts|tsx|jsx|py|json|md|txt|csv|svg|xml|ya?ml|toml|ini|sql|sh|ps1|java|kt|c|h|cpp|hpp|cs|go|rs|rb|php|lua|swift)$/i;
/** What is worth going back to: finished things, not their parts. */
const SHOWN = /\.(html?|py|docx|pptx|xlsx|pdf|md|csv|svg)$/i;
const TYPES: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".htm": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".gif": "image/gif",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".ttf": "font/ttf",
  ".mp3": "audio/mpeg",
  ".wav": "audio/wav",
  ".ogg": "audio/ogg",
  ".mp4": "video/mp4",
  ".webm": "video/webm",
  ".txt": "text/plain; charset=utf-8",
  ".pdf": "application/pdf",
};

const STARTERS: Record<CodeKind, (name: string) => Record<string, string>> = {
  empty: () => ({}),
  web: (name) => ({
    "index.html": `<!doctype html>\n<html lang="en">\n  <head>\n    <meta charset="utf-8" />\n    <meta name="viewport" content="width=device-width, initial-scale=1" />\n    <title>${name}</title>\n    <link rel="stylesheet" href="style.css" />\n  </head>\n  <body>\n    <main>\n      <h1>${name}</h1>\n    </main>\n    <script src="script.js"></script>\n  </body>\n</html>\n`,
    "style.css": `:root {\n  color-scheme: dark;\n}\n\nbody {\n  margin: 0;\n  font-family: "Segoe UI", system-ui, sans-serif;\n}\n\nmain {\n  max-width: 70ch;\n  margin: 0 auto;\n  padding: 4rem 1.5rem;\n}\n`,
    "script.js": `"use strict";\n`,
  }),
  python: (name) => ({
    "main.py": `"""${name}."""\n\n\ndef main() -> None:\n    print("Hello from ${name}")\n\n\nif __name__ == "__main__":\n    main()\n`,
  }),
  node: (name) => ({
    "package.json": `${JSON.stringify({ name: name.toLowerCase().replace(/[^a-z0-9-]+/g, "-"), version: "0.1.0", private: true, type: "module", scripts: { start: "node index.js" } }, null, 2)}\n`,
    "index.js": `console.log("Hello from ${name}");\n`,
  }),
};

const inside = (root: string, file: string) => file === root || file.startsWith(root.endsWith(path.sep) ? root : root + path.sep);
const slashes = (p: string) => p.split(path.sep).join("/");

export class CodeFolders {
  private readonly known = new Map<string, string>();
  private readonly watchers = new Map<string, fs.FSWatcher>();
  private workspace: string | null = null;

  constructor(
    /** Remembers which folders were opened. */
    private readonly memory: string,
    /** V.O.I.D.'s own program and data: shown, never changed from here. */
    private readonly own: readonly string[],
    private readonly changed: (id: string) => void,
  ) {
    for (const folder of this.recent()) this.known.set(this.idOf(folder), folder);
  }

  setWorkspace(folder: string): void {
    this.workspace = path.resolve(folder);
    this.known.set(this.idOf(this.workspace), this.workspace);
  }

  get home(): string | null {
    return this.workspace;
  }

  private idOf(folder: string): string {
    return createHash("sha256").update(folder.toLowerCase()).digest("hex").slice(0, 16);
  }

  private recent(): string[] {
    try {
      const list: unknown = JSON.parse(fs.readFileSync(this.memory, "utf8"));
      return Array.isArray(list) ? list.filter((f): f is string => typeof f === "string" && path.isAbsolute(f)).slice(0, MAX_RECENT) : [];
    } catch {
      return [];
    }
  }

  private remember(folder: string): CodeFolder {
    const list = [folder, ...this.recent().filter((f) => f.toLowerCase() !== folder.toLowerCase())].slice(0, MAX_RECENT);
    fs.mkdirSync(path.dirname(this.memory), { recursive: true });
    fs.writeFileSync(this.memory, JSON.stringify(list, null, 2));
    this.known.set(this.idOf(folder), folder);
    return this.describe(folder);
  }

  private readOnly(folder: string): boolean {
    if (this.workspace && inside(this.workspace, folder)) return false;
    return this.own.some((mine) => inside(path.resolve(mine).toLowerCase(), folder.toLowerCase()));
  }

  private describe(folder: string): CodeFolder {
    const inWorkspace = this.workspace && inside(this.workspace, folder) ? slashes(path.relative(this.workspace, folder)) : null;
    return { id: this.idOf(folder), name: path.basename(folder) || folder, path: folder, readOnly: this.readOnly(folder), inWorkspace };
  }

  /** The folder with this id, which the owner opened before. */
  root(id: unknown): string {
    const folder = typeof id === "string" ? this.known.get(id) : undefined;
    if (!folder) throw new InvalidInput("this folder is not open");
    return folder;
  }

  /** A path below a folder, also after links and junctions are followed. */
  resolve(id: unknown, relative: unknown): string {
    const root = this.root(id);
    if (typeof relative !== "string" || relative.length > 1_000 || relative.includes("\0")) throw new InvalidInput("file path invalid");
    const target = path.resolve(root, relative);
    if (!inside(root, target) || /:/.test(path.relative(root, target))) throw new InvalidInput("this file is outside the open folder");
    let there = target;
    while (!fs.existsSync(there) && there !== root) there = path.dirname(there);
    if (!inside(fs.realpathSync.native(root), fs.realpathSync.native(there))) throw new InvalidInput("this file is outside the open folder");
    return target;
  }

  private writable(id: unknown, relative: unknown): string {
    const target = this.resolve(id, relative);
    if (target === this.root(id)) throw new InvalidInput("choose a file in the folder");
    if (this.readOnly(target)) throw new InvalidInput("V.O.I.D.'s own files are read-only here");
    return target;
  }

  folders(): CodeFolder[] {
    return this.recent()
      .filter((f) => fs.existsSync(f))
      .map((f) => this.describe(f));
  }

  forget(id: unknown): CodeFolder[] {
    const root = this.root(id);
    fs.writeFileSync(this.memory, JSON.stringify(this.recent().filter((f) => f !== root), null, 2));
    return this.folders();
  }

  async pick(win: BrowserWindow | null): Promise<CodeFolder | null> {
    const options = { title: "Open folder", properties: ["openDirectory", "createDirectory"] as Array<"openDirectory" | "createDirectory"> };
    const picked = win ? await dialog.showOpenDialog(win, options) : await dialog.showOpenDialog(options);
    const folder = picked.filePaths[0];
    return picked.canceled || !folder ? null : this.remember(path.resolve(folder));
  }

  /** One file chosen in Windows' dialog: its folder opens with it. */
  async pickFile(win: BrowserWindow | null): Promise<CodeOpened | null> {
    const options = { title: "Open file", properties: ["openFile"] as Array<"openFile"> };
    const picked = win ? await dialog.showOpenDialog(win, options) : await dialog.showOpenDialog(options);
    const file = picked.filePaths[0];
    if (picked.canceled || !file) return null;
    return { folder: this.remember(path.dirname(path.resolve(file))), main: path.basename(file), files: [path.basename(file)] };
  }

  open(id: unknown): CodeFolder {
    const root = this.root(id);
    if (!fs.existsSync(root)) throw new InvalidInput("this folder is no longer there");
    return this.remember(root);
  }

  create(name: unknown, kind: unknown): CodeOpened {
    if (!this.workspace) throw new InvalidInput("the workspace is not ready yet");
    if (typeof name !== "string" || !/^[\p{L}\p{N}][\p{L}\p{N} ._()-]{0,59}$/u.test(name.trim())) throw new InvalidInput("Use letters, numbers, spaces and dashes for the name.");
    const starter = STARTERS[kind as CodeKind];
    if (!starter) throw new InvalidInput("unknown kind of project");
    const folder = path.join(this.workspace, "projects", name.trim().replace(/[. ]+$/, ""));
    if (fs.existsSync(folder)) throw new InvalidInput("There is a project with this name already.");
    fs.mkdirSync(folder, { recursive: true });
    const files = starter(name.trim());
    for (const [file, text] of Object.entries(files)) fs.writeFileSync(path.join(folder, file), text);
    return { folder: this.remember(folder), main: Object.keys(files)[0] ?? null, files: Object.keys(files) };
  }

  /**
   * Something V.O.I.D. made: its own folder, with everything that belongs to it. A single document among others opens
   * with the files of the same name, and with those its page uses.
   */
  openMade(relative: unknown): CodeOpened {
    if (!this.workspace) throw new InvalidInput("the workspace is not ready yet");
    const file = this.resolve(this.idOf(this.workspace), relative);
    if (!fs.existsSync(file)) throw new InvalidInput("this file is no longer there");
    const folder = path.dirname(file);
    const shared = folder === this.workspace || (path.dirname(folder) === this.workspace && MIXED.has(path.basename(folder).toLowerCase()));
    const used = /\.html?$/i.test(file) ? new Set([...fs.readFileSync(file, "utf8").slice(0, 500_000).matchAll(/(?:src|href)\s*=\s*["']([^"'#?:]+)/gi)].map((m) => m[1])) : new Set<string>();
    const stem = path.basename(file, path.extname(file));
    const main = path.basename(file);
    const files = fs
      .readdirSync(folder, { withFileTypes: true })
      .filter((e) => e.isFile() && RELATED.test(e.name) && !e.name.startsWith(".") && (!shared || used.has(e.name) || path.basename(e.name, path.extname(e.name)) === stem))
      .map((e) => e.name)
      .slice(0, 12);
    // The page first, then its style, then its program.
    const order = (f: string) => (f === main ? 0 : /\.html?$/i.test(f) ? 1 : /\.css$/i.test(f) ? 2 : /\.(m?js|tsx?|jsx|py)$/i.test(f) ? 3 : 4);
    files.sort((a, b) => order(a) - order(b) || a.localeCompare(b));
    return { folder: this.remember(folder), main, files: files.includes(main) ? files : [main, ...files] };
  }

  /** The newest things V.O.I.D. made. Projects are left out: they are in the list of folders. */
  async made(): Promise<CodeMade[]> {
    if (!this.workspace) return [];
    const root = this.workspace;
    const found: CodeMade[] = [];
    for await (const file of this.walk(root)) {
      const relative = slashes(path.relative(root, file));
      if (relative.startsWith("projects/") || !SHOWN.test(file)) continue;
      const stat = await fs.promises.stat(file).catch(() => null);
      if (stat) found.push({ path: relative, changed: stat.mtimeMs });
    }
    return found.sort((a, b) => b.changed - a.changed).slice(0, MAX_MADE);
  }

  list(id: unknown, relative: unknown): CodeEntry[] {
    const folder = this.resolve(id, relative);
    const root = this.root(id);
    return fs
      .readdirSync(folder, { withFileTypes: true })
      .filter((e) => !HIDDEN.has(e.name))
      .map((e) => ({ name: e.name, path: slashes(path.relative(root, path.join(folder, e.name))), dir: e.isDirectory() }))
      .sort((a, b) => Number(b.dir) - Number(a.dir) || a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }));
  }

  private async *walk(root: string): AsyncGenerator<string> {
    const waiting = [root];
    let found = 0;
    while (waiting.length > 0 && found < MAX_FOUND) {
      const folder = waiting.shift() as string;
      const entries = await fs.promises.readdir(folder, { withFileTypes: true }).catch(() => []);
      for (const e of entries) {
        if (HIDDEN.has(e.name)) continue;
        if (e.isDirectory()) {
          if (!HEAVY.has(e.name)) waiting.push(path.join(folder, e.name));
        } else if (e.isFile()) {
          found += 1;
          yield path.join(folder, e.name);
          if (found >= MAX_FOUND) return;
        }
      }
    }
  }

  async files(id: unknown): Promise<string[]> {
    const root = this.root(id);
    const found: string[] = [];
    for await (const file of this.walk(root)) found.push(slashes(path.relative(root, file)));
    return found.sort((a, b) => a.localeCompare(b));
  }

  async search(id: unknown, query: unknown, exactCase: boolean): Promise<CodeHit[]> {
    const root = this.root(id);
    if (typeof query !== "string" || query.length > 200) throw new InvalidInput("search text invalid");
    if (!query) return [];
    const wanted = exactCase ? query : query.toLowerCase();
    const hits: CodeHit[] = [];
    for await (const file of this.walk(root)) {
      const stat = await fs.promises.stat(file).catch(() => null);
      if (!stat || stat.size > 1_000_000) continue;
      const data = await fs.promises.readFile(file).catch(() => null);
      if (!data || data.subarray(0, 4_000).includes(0)) continue;
      const lines = data.toString("utf8").split(/\r?\n/);
      for (const [i, line] of lines.entries()) {
        const at = (exactCase ? line : line.toLowerCase()).indexOf(wanted);
        if (at < 0) continue;
        const from = Math.max(0, at - 40);
        hits.push({ path: slashes(path.relative(root, file)), line: i + 1, column: at + 1, text: line.slice(from, from + 200), at: at - from });
        if (hits.length >= MAX_HITS) return hits;
      }
    }
    return hits;
  }

  read(id: unknown, relative: unknown): CodeFile {
    const file = this.resolve(id, relative);
    const stat = fs.statSync(file);
    if (!stat.isFile()) throw new InvalidInput("this is not a file");
    if (stat.size > MAX_TEXT) return { text: null, changed: stat.mtimeMs, why: "This file is too large to edit here." };
    const data = fs.readFileSync(file);
    if (data[0] === 0xff && data[1] === 0xfe) return { text: data.subarray(2).toString("utf16le"), changed: stat.mtimeMs, why: "Saving changes this file to UTF-8." };
    if (data.subarray(0, 8_000).includes(0)) return { text: null, changed: stat.mtimeMs, why: "This is not a text file." };
    return { text: data.toString("utf8").replace(/^\uFEFF/, ""), changed: stat.mtimeMs, why: null };
  }

  /** `known` is when the file was read. When something else changed it since then, nothing is written. */
  write(id: unknown, relative: unknown, text: unknown, known: unknown): { changed: number; conflict: boolean } {
    if (typeof text !== "string" || text.length > MAX_TEXT) throw new InvalidInput("file text invalid");
    const file = this.writable(id, relative);
    const stat = fs.existsSync(file) ? fs.statSync(file) : null;
    if (stat && typeof known === "number" && Math.abs(stat.mtimeMs - known) > 2) return { changed: stat.mtimeMs, conflict: true };
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, text);
    return { changed: fs.statSync(file).mtimeMs, conflict: false };
  }

  make(id: unknown, relative: unknown, dir: boolean): string {
    const target = this.writable(id, relative);
    if (/[<>:"|?*]/.test(path.basename(target))) throw new InvalidInput("This name has a character Windows does not allow.");
    if (fs.existsSync(target)) throw new InvalidInput("There is something with this name already.");
    fs.mkdirSync(dir ? target : path.dirname(target), { recursive: true });
    if (!dir) fs.writeFileSync(target, "", { flag: "wx" });
    return slashes(path.relative(this.root(id), target));
  }

  rename(id: unknown, relative: unknown, to: unknown): string {
    const from = this.writable(id, relative);
    const target = this.writable(id, to);
    if (/[<>:"|?*]/.test(path.basename(target))) throw new InvalidInput("This name has a character Windows does not allow.");
    if (fs.existsSync(target) && target.toLowerCase() !== from.toLowerCase()) throw new InvalidInput("There is something with this name already.");
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.renameSync(from, target);
    return slashes(path.relative(this.root(id), target));
  }

  /** To the recycle bin, never for good. */
  async trash(id: unknown, relative: unknown): Promise<void> {
    await shell.trashItem(this.writable(id, relative));
  }

  reveal(id: unknown, relative: unknown): void {
    shell.showItemInFolder(this.resolve(id, relative));
  }

  /** In the app Windows uses for it: a page in the browser, a document in Word. Programs are not started this way. */
  async openOutside(id: unknown, relative: unknown): Promise<void> {
    const file = this.resolve(id, relative);
    if (!/\.(html?|pdf|docx?|xlsx?|pptx?|csv|txt|md|png|jpe?g|gif|webp|svg|mp[34]|wav|webm)$/i.test(file)) throw new InvalidInput("Run this from the terminal.");
    const problem = await shell.openPath(file);
    if (problem) throw new InvalidInput(problem);
  }

  /** Tell the window when something in the folder changes, also from outside. One folder at a time. */
  watch(id: unknown): void {
    const root = this.root(id);
    for (const w of this.watchers.values()) w.close();
    this.watchers.clear();
    let timer: NodeJS.Timeout | null = null;
    try {
      const watcher = fs.watch(root, { recursive: true }, (_event, name) => {
        if (name && String(name).split(/[\\/]/).some((part) => HEAVY.has(part))) return;
        if (timer) clearTimeout(timer);
        timer = setTimeout(() => this.changed(String(id)), 250);
      });
      watcher.on("error", () => watcher.close());
      this.watchers.set(String(id), watcher);
    } catch {
      // Network folders cannot always be watched. The tree then refreshes on request.
    }
  }

  /** A file of an open folder for the preview, as a web server would give it. */
  serve(id: string, relative: string): { body: Buffer; type: string } | null {
    try {
      const file = this.resolve(id, relative);
      const type = TYPES[path.extname(file).toLowerCase()];
      if (!type || fs.statSync(file).size > 200_000_000) return null;
      return { body: fs.readFileSync(file), type };
    } catch {
      return null;
    }
  }

  close(): void {
    for (const w of this.watchers.values()) w.close();
    this.watchers.clear();
  }
}
