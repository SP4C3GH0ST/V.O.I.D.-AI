import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type * as Pty from "node-pty";
import type { ShellChoice } from "./bridge";
import { InvalidInput } from "./validate";

const MAX_OPEN = 8;

/** The shells on this PC, the best one first. */
export function shells(): ShellChoice[] {
  if (process.platform !== "win32") {
    const shell = process.env.SHELL ?? "/bin/bash";
    return [{ id: "sh", label: path.basename(shell), file: shell, args: [] }];
  }
  const windows = process.env.SYSTEMROOT ?? "C:\\Windows";
  const programs = process.env.ProgramFiles ?? "C:\\Program Files";
  const local = process.env.LOCALAPPDATA ?? "";
  const all: ShellChoice[] = [
    { id: "pwsh", label: "PowerShell 7", file: path.join(programs, "PowerShell", "7", "pwsh.exe"), args: ["-NoLogo"] },
    { id: "powershell", label: "PowerShell", file: path.join(windows, "System32", "WindowsPowerShell", "v1.0", "powershell.exe"), args: ["-NoLogo"] },
    { id: "cmd", label: "Command Prompt", file: path.join(windows, "System32", "cmd.exe"), args: [] },
    { id: "bash", label: "Git Bash", file: path.join(programs, "Git", "bin", "bash.exe"), args: ["--login", "-i"] },
    { id: "bash-user", label: "Git Bash", file: path.join(local, "Programs", "Git", "bin", "bash.exe"), args: ["--login", "-i"] },
  ];
  return all.filter((s) => fs.existsSync(s.file));
}

/** What the shell inherits: the owner's own environment, without anything that belongs to V.O.I.D. */
export function shellEnv(env: NodeJS.ProcessEnv): Record<string, string> {
  const kept: Record<string, string> = {};
  for (const [name, value] of Object.entries(env))
    if (value !== undefined && !/^(VOID_|ELECTRON_|NODE_OPTIONS$|PYTHONPATH$|VIRTUAL_ENV)/i.test(name)) kept[name] = value;
  return { ...kept, TERM_PROGRAM: "VOID", COLORTERM: "truecolor" };
}

/** Real terminals: the owner's own shell, started in the folder that is open. Only what they type runs in it. */
export class Terminals {
  private readonly open = new Map<string, Pty.IPty>();

  constructor(
    private readonly data: (id: string, text: string) => void,
    private readonly ended: (id: string, code: number) => void,
  ) {}

  start(cwd: string, shellId: unknown, cols: unknown, rows: unknown): { id: string; label: string } {
    if (this.open.size >= MAX_OPEN) throw new InvalidInput(`Close a terminal first: ${MAX_OPEN} are open.`);
    const found = shells();
    const shell = found.find((s) => s.id === shellId) ?? found[0];
    if (!shell) throw new InvalidInput("no shell was found on this PC");
    let pty: typeof Pty;
    try {
      // Loaded on demand: when the module does not fit this PC, only the terminal is missing.
      pty = require("node-pty") as typeof Pty;
    } catch {
      throw new InvalidInput("The terminal could not be loaded. Run npm install in the V.O.I.D. folder.");
    }
    const id = randomUUID();
    const term = pty.spawn(shell.file, shell.args, { name: "xterm-256color", cwd, env: shellEnv(process.env), cols: size(cols, 80, 500), rows: size(rows, 24, 200) });
    this.open.set(id, term);
    term.onData((text) => this.data(id, text));
    term.onExit(({ exitCode }) => {
      this.open.delete(id);
      this.ended(id, exitCode);
    });
    return { id, label: shell.label };
  }

  private get(id: unknown): Pty.IPty {
    const term = typeof id === "string" ? this.open.get(id) : undefined;
    if (!term) throw new InvalidInput("this terminal is closed");
    return term;
  }

  write(id: unknown, text: unknown): void {
    if (typeof text !== "string" || text.length > 1_000_000) throw new InvalidInput("terminal input invalid");
    this.get(id).write(text);
  }

  resize(id: unknown, cols: unknown, rows: unknown): void {
    this.get(id).resize(size(cols, 80, 500), size(rows, 24, 200));
  }

  kill(id: unknown): void {
    this.get(id).kill();
  }

  close(): void {
    for (const term of this.open.values()) term.kill();
    this.open.clear();
  }
}

function size(value: unknown, otherwise: number, most: number): number {
  return typeof value === "number" && Number.isFinite(value) && value >= 2 ? Math.min(most, Math.floor(value)) : otherwise;
}
