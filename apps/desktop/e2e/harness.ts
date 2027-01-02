import { _electron as electron, type ElectronApplication, type Locator, type Page } from "@playwright/test";
import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const ROOT = path.resolve(__dirname, "..", "..", "..");
export const APP_DIR = path.resolve(__dirname, "..");
export const SCREENS_DIR = path.join(APP_DIR, "test-results", "screens");

/**
 * An API on its own port, data directory and database (void_test, emptied first), so the harness never touches
 * a running V.O.I.D. or the owner's history. The fixture runtime never calls a model; the openclaw runtime
 * starts its own supervised gateway and uses local Ollama.
 */
export class TestApi {
  readonly token = randomBytes(32).toString("hex");
  readonly url: string;
  private proc: ChildProcess | null = null;
  private readonly dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "void-e2e-api-"));

  constructor(
    readonly port = 8775,
    readonly runtime: "fixture" | "openclaw" | "assistant" = "fixture",
    readonly opts: { module?: string; env?: Record<string, string> } = {},
  ) {
    this.url = `http://127.0.0.1:${port}`;
  }

  async start(): Promise<void> {
    const python = path.join(ROOT, ".venv", "Scripts", "python.exe");
    const reset = spawnSync(python, [path.join(ROOT, "scripts", "reset_test_db.py")], {
      cwd: ROOT,
      env: { ...process.env, PYTHONPATH: ROOT },
      encoding: "utf8",
      windowsHide: true,
    });
    if (reset.status !== 0) throw new Error(`could not reset void_test:\n${reset.stderr.slice(-2000)}`);
    const log = fs.openSync(path.join(this.dataDir, "api.log"), "a");
    this.proc = spawn(python, ["-m", this.opts.module ?? "services.api"], {
      cwd: ROOT,
      env: {
        ...process.env,
        VOID_API_TOKEN: this.token,
        VOID_RUNTIME: this.runtime,
        VOID_API_PORT: String(this.port),
        VOID_DATA_DIR: this.dataDir,
        VOID_PERSONAL_DIR: path.join(this.dataDir, "personal"),
        // Never the owner's Downloads folder.
        VOID_WORKSPACE_ROOT: path.join(this.dataDir, "workspace"),
        VOID_DB_NAME: "void_test",
        // Tests must not react to the owner's own notifications or games.
        VOID_COMPANION: "false",
        // Nothing is looked up on the internet.
        VOID_MODEL_LIBRARY: "off",
        ...this.opts.env,
      },
      stdio: ["ignore", log, log],
      windowsHide: true,
    });
    const deadline = Date.now() + 150_000;
    while (Date.now() < deadline) {
      if (this.proc.exitCode !== null) throw new Error(`test API exited; see ${this.dataDir}\\api.log`);
      if (await this.runtimeReady()) return;
      await new Promise((r) => setTimeout(r, 500));
    }
    throw new Error(`test API runtime not ready within 150 s; see ${this.dataDir}\\api.log`);
  }

  private async runtimeReady(): Promise<boolean> {
    try {
      const r = await fetch(`${this.url}/v1/health`, { headers: { Authorization: `Bearer ${this.token}` } });
      if (!r.ok) return false;
      const body = (await r.json()) as { components: { name: string; status: string }[] };
      return body.components.some((c) => c.name === "runtime" && c.status === "ok");
    } catch {
      return false;
    }
  }

  log(): string {
    return fs.readFileSync(path.join(this.dataDir, "api.log"), "utf8");
  }

  /** What the service wrote into a file of its data folder, or nothing. */
  kept(file: string): string {
    try {
      return fs.readFileSync(path.join(this.dataDir, file), "utf8");
    } catch {
      return "";
    }
  }

  /** Waits until the chat model is loaded. From a slow drive the first time after a restart takes minutes. */
  async warmed(model = "ollama/gemma4:12b"): Promise<void> {
    const deadline = Date.now() + 6 * 60_000;
    while (Date.now() < deadline) {
      const r = await fetch(`${this.url}/v1/models/warm`, {
        method: "POST",
        headers: { Authorization: `Bearer ${this.token}`, "Content-Type": "application/json" },
        body: JSON.stringify({ model }),
      });
      if (r.ok && !((await r.json()) as { warming: boolean }).warming) return;
      await new Promise((done) => setTimeout(done, 1000));
    }
    throw new Error(`${model} did not load within six minutes`);
  }

  /** Abrupt termination, as when the API crashes. */
  kill(): void {
    this.proc?.kill();
  }

  async stop(): Promise<void> {
    if (!this.proc || this.proc.exitCode !== null) return;
    try {
      await fetch(`${this.url}/v1/system/shutdown`, { method: "POST", headers: { Authorization: `Bearer ${this.token}` } });
    } catch {
      // fall through to kill
    }
    const exited = await new Promise<boolean>((resolve) => {
      const t = setTimeout(() => resolve(false), 15_000);
      this.proc?.once("exit", () => {
        clearTimeout(t);
        resolve(true);
      });
    });
    if (!exited) this.proc.kill();
  }
}

export interface Desktop {
  app: ElectronApplication;
  page: Page;
}

/** Launches the built desktop shell against `api` with an isolated profile (own settings and single-instance lock). */
export async function launchDesktop(api: TestApi, opts: { scale?: number } = {}): Promise<Desktop> {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "void-e2e-profile-"));
  const args = [`--user-data-dir=${profile}`];
  if (opts.scale) args.push(`--force-device-scale-factor=${opts.scale}`);
  args.push(APP_DIR);
  const app = await electron.launch({
    executablePath: path.join(ROOT, "node_modules", "electron", "dist", "electron.exe"),
    args,
    env: { ...process.env, VOID_API_TOKEN: api.token, VOID_API_URL: api.url } as Record<string, string>,
  });
  await app.firstWindow();
  // The ambient orb opens with the app, and either window can be first.
  const isMain = (w: Page) => w.url().startsWith("file:") && !w.url().includes("#orb");
  const deadline = Date.now() + 30_000;
  while (!app.windows().some(isMain) && Date.now() < deadline) await new Promise((r) => setTimeout(r, 100));
  const page = app.windows().find(isMain);
  // A browser profile is 13 MB, and nobody looks at it again.
  app.on("close", () => setTimeout(() => fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }), 500));
  if (!page) throw new Error("the main window did not open");
  // Playwright's input does not go through the OS, so the real mouse can be shut out: a stray click in these
  // visible windows would change what is being tested.
  await app.evaluate(({ app: electronApp, BrowserWindow }) => {
    for (const w of BrowserWindow.getAllWindows()) w.setIgnoreMouseEvents(true);
    electronApp.on("browser-window-created", (_e, w) => w.setIgnoreMouseEvents(true));
  });
  await page.waitForSelector("[data-testid=core-stage]");
  // Tests that need the orb open it themselves.
  await page.evaluate(() => (window as unknown as { void: { setOrb(on: boolean): Promise<unknown> } }).void.setOrb(false));
  return { app, page };
}

/** Sets the main window's content size in physical pixels for the given scale factor. */
export async function setContentPixels(app: ElectronApplication, width: number, height: number, scale = 1): Promise<void> {
  await app.evaluate(
    ({ BrowserWindow }, s) => {
      const w = BrowserWindow.getAllWindows().find((x) => !x.webContents.getURL().includes("#orb"));
      w?.setContentSize(s.w, s.h);
    },
    { w: Math.round(width / scale), h: Math.round(height / scale) },
  );
}

export async function shot(page: Page, name: string): Promise<string> {
  fs.mkdirSync(SCREENS_DIR, { recursive: true });
  const file = path.join(SCREENS_DIR, `${name}.png`);
  await page.screenshot({ path: file });
  return file;
}

/** Unfolds how a reply was made. The steps are open while V.O.I.D. works and folded away afterwards. */
export async function openSteps(reply: Locator): Promise<void> {
  const head = reply.locator("button.trail-head");
  await head.waitFor({ timeout: 60_000 });
  if ((await head.getAttribute("aria-expanded")) !== "true") await head.click();
}

/** Records every data-status the core stage takes, so short-lived states are not missed by polling. */
export async function recordStatuses(page: Page): Promise<void> {
  await page.evaluate(() => {
    const w = window as unknown as { __statuses: string[] };
    w.__statuses = [];
    const el = document.querySelector("[data-testid=core-stage]");
    if (!el) return;
    w.__statuses.push(el.getAttribute("data-status") ?? "");
    new MutationObserver(() => {
      const s = document.querySelector("[data-testid=core-stage]")?.getAttribute("data-status") ?? "";
      if (w.__statuses[w.__statuses.length - 1] !== s) w.__statuses.push(s);
    }).observe(document.body, { subtree: true, attributes: true, attributeFilter: ["data-status"], childList: true });
  });
}

/** Sends through the API directly, as if another device or window had used that conversation. */
export async function apiPost<T>(api: TestApi, path: string, body?: unknown): Promise<T> {
  const r = await fetch(`${api.url}${path}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${api.token}`, "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return (await r.json()) as T;
}

export function statuses(page: Page): Promise<string[]> {
  return page.evaluate(() => (window as unknown as { __statuses: string[] }).__statuses);
}

/** About 400 words: the fixture streams one word per 20 ms, so the run stays visible for several seconds. */
export const LONG_MESSAGE = Array.from({ length: 400 }, (_, i) => `word${i}`).join(" ");
