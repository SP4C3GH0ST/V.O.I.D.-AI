import { app, BrowserWindow, ipcMain, Menu, session, shell, type IpcMainInvokeEvent } from "electron";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { ApiClient, EventStream } from "./api";
import { CHANNELS, type BridgeResult } from "./bridge";
import { InvalidInput, loopbackUrl, messageText, uuid } from "./validate";

// The token arrives from scripts/dev.ps1 and is removed from the environment so no child process inherits it.
const token = process.env.VOID_API_TOKEN ?? "";
delete process.env.VOID_API_TOKEN;
const apiBase = loopbackUrl(process.env.VOID_API_URL ?? "http://127.0.0.1:8765");

const rendererIndex = path.join(__dirname, "..", "dist", "index.html");
const rendererUrl = pathToFileURL(rendererIndex).href;

const logFile = path.join(process.env.LOCALAPPDATA ?? app.getPath("userData"), "VOID", "logs", "desktop.log");

/** Windows GUI processes have no console, so diagnostics go to a file. Never log tokens or message text. */
function log(line: string): void {
  try {
    fs.mkdirSync(path.dirname(logFile), { recursive: true });
    fs.appendFileSync(logFile, `${new Date().toISOString()} ${line}\n`);
  } catch {
    // Logging must never take the shell down.
  }
}

let win: BrowserWindow | null = null;

function fromOurRenderer(event: IpcMainInvokeEvent): boolean {
  return win !== null && event.sender === win.webContents && event.senderFrame?.url === rendererUrl;
}

function handle(channel: string, fn: (...args: unknown[]) => Promise<BridgeResult<unknown>>): void {
  ipcMain.handle(channel, async (event, ...args: unknown[]) => {
    if (!fromOurRenderer(event)) return { ok: false, error: "rejected: unknown sender" };
    try {
      return await fn(...args);
    } catch (e) {
      if (e instanceof InvalidInput) return { ok: false, error: e.message };
      return { ok: false, error: "internal error in desktop shell" };
    }
  });
}

function registerIpc(client: ApiClient): void {
  handle(CHANNELS.health, () => client.request("GET", "/v1/health"));
  handle(CHANNELS.capabilities, () => client.request("GET", "/v1/capabilities"));
  handle(CHANNELS.listConversations, () => client.request("GET", "/v1/conversations"));
  handle(CHANNELS.createConversation, () => client.request("POST", "/v1/conversations"));
  handle(CHANNELS.listEvents, (id) =>
    client.request("GET", `/v1/events?limit=1000&conversation_id=${uuid(id, "conversation id")}`),
  );
  handle(CHANNELS.sendMessage, (id, text) =>
    client.request("POST", `/v1/conversations/${uuid(id, "conversation id")}/messages`, { text: messageText(text) }),
  );
  handle(CHANNELS.cancelRun, (id) => client.request("POST", `/v1/runs/${uuid(id, "run id")}/cancel`));
}

function harden(): void {
  const ses = session.defaultSession;
  ses.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
  ses.setPermissionCheckHandler(() => false);
  ses.webRequest.onBeforeRequest((details, callback) => {
    const allowed = details.url.startsWith("file://") || details.url.startsWith("devtools://");
    callback({ cancel: !allowed });
  });
  app.on("web-contents-created", (_e, contents) => {
    contents.on("will-navigate", (event) => event.preventDefault());
    contents.on("will-attach-webview", (event) => event.preventDefault());
    contents.setWindowOpenHandler(({ url }) => {
      if (url.startsWith("https://")) void shell.openExternal(url);
      return { action: "deny" };
    });
  });
}

function createWindow(): BrowserWindow {
  const window = new BrowserWindow({
    width: 1180,
    height: 780,
    minWidth: 820,
    minHeight: 560,
    backgroundColor: "#07080c",
    title: "V.O.I.D.",
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      nodeIntegrationInWorker: false,
      webSecurity: true,
      allowRunningInsecureContent: false,
      spellcheck: false,
      devTools: !app.isPackaged,
    },
  });
  window.once("ready-to-show", () => window.show());
  const wc = window.webContents;
  wc.on("preload-error", (_e, file, error) => log(`renderer preload failed (${file}): ${error.message}`));
  wc.on("did-fail-load", (_e, code, description, url) => log(`renderer load failed ${code} ${description} ${url}`));
  wc.on("render-process-gone", (_e, details) => log(`renderer process gone: ${details.reason}`));
  wc.on("console-message", (event) => {
    if (event.level === "error" || event.level === "warning") log(`renderer ${event.level}: ${event.message}`);
  });
  void window.loadFile(rendererIndex);
  return window;
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (win?.isMinimized()) win.restore();
    win?.focus();
  });
  app.whenReady().then(() => {
    if (token.length < 32) {
      console.error("VOID_API_TOKEN is missing; start V.O.I.D. with scripts/dev.ps1");
      app.exit(2);
      return;
    }
    harden();
    Menu.setApplicationMenu(null);
    const client = new ApiClient(apiBase, token);
    registerIpc(client);
    win = createWindow();
    const stream = new EventStream(
      apiBase,
      token,
      (frame) => win?.webContents.send(CHANNELS.event, frame),
      (state) => win?.webContents.send(CHANNELS.connection, state),
    );
    win.webContents.once("did-finish-load", async () => {
      const head = await client.request<{ seq: number }>("GET", "/v1/events/head");
      stream.start(head.ok ? head.value.seq : 0);
    });
    app.on("before-quit", () => stream.stop());
  });
  app.on("window-all-closed", () => app.quit());
}
