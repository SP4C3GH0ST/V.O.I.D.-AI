import {
  app,
  BrowserWindow,
  clipboard,
  dialog,
  ipcMain,
  Menu,
  nativeImage,
  nativeTheme,
  protocol,
  screen,
  session,
  shell,
  Tray,
  type IpcMainInvokeEvent,
} from "electron";
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { ApiClient, CODE_EDIT_TIMEOUT_MS, EventStream, VOICE_SETUP_TIMEOUT_MS, VOICE_TURN_TIMEOUT_MS } from "./api";
import { CHANNELS, RECENT_EVENTS, type BridgeResult, type ConnectionState, type FilePreviewOut } from "./bridge";
import type { FileRenderOut, SuiteOut } from "@void/contracts";
import { CodeFolders } from "./code";
import { applyStaticIcon } from "./icon";
import { shells, Terminals } from "./terminal";
import {
  agentAction,
  agentProposal,
  agentRunInput,
  bool,
  codeEdit,
  editKey,
  folderChoice,
  modelPlace,
  conversationPatch,
  copyText,
  frameReport,
  InvalidInput,
  learnStep,
  voiceName,
  loopbackUrl,
  messageText,
  modelName,
  nodeId,
  noticeId,
  paneWidth,
  preferences,
  projectAction,
  projectDemo,
  searchQuery,
  sendOptions,
  speakText,
  toolExecuteRequest,
  toolRequest,
  trioTopic,
  updateChoice,
  uuid,
  workspacePath,
  workspaceText,
} from "./validate";

// Must match scripts/make-shortcut.ps1 so pin/relaunch groups with V.O.I.D., not Electron.
if (process.platform === "win32") {
  app.setAppUserModelId("VOID.Desktop");
}
// Keep the OS caption / title bar on the same pure black as the app shell.
nativeTheme.themeSource = "dark";
app.setName("V.O.I.D.");

// Artifact pages are served on their own scheme so embedded CSS is not blocked by the app CSP.
protocol.registerSchemesAsPrivileged([
  {
    scheme: "void-artifact",
    privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true, stream: true },
  },
]);

// The token arrives from scripts/dev.ps1 and is removed from the environment so no child process inherits it.
const token = process.env.VOID_API_TOKEN ?? "";
delete process.env.VOID_API_TOKEN;
const apiBase = loopbackUrl(process.env.VOID_API_URL ?? "http://127.0.0.1:8765");

/** dist-electron → desktop → apps → VOID repo root. */
const repoRoot = path.resolve(__dirname, "..", "..", "..");

/** Taskbar pin / bare VOID.exe has no token — hand off to launch.ps1 so API + desktop come up together. */
function relaunchFullStack(): void {
  const launch = path.join(repoRoot, "scripts", "launch.ps1");
  spawn(
    "powershell.exe",
    ["-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-WindowStyle", "Hidden", "-File", launch],
    { detached: true, stdio: "ignore", windowsHide: true, cwd: repoRoot },
  ).unref();
}

const rendererIndex = path.join(__dirname, "..", "dist", "index.html");
const rendererUrl = pathToFileURL(rendererIndex).href;
const assets = path.join(__dirname, "..", "assets");

const logDir = path.join(process.env.LOCALAPPDATA ?? app.getPath("userData"), "VOID", "logs");
const logFile = path.join(logDir, "desktop.log");

/** Windows GUI processes have no console, so diagnostics go to a file. Never log tokens or message text. */
function log(line: string): void {
  try {
    fs.mkdirSync(logDir, { recursive: true });
    fs.appendFileSync(logFile, `${new Date().toISOString()} [${process.pid}] ${line}\n`);
  } catch {
    // Logging must never take the shell down.
  }
}

let win: BrowserWindow | null = null;
let orb: BrowserWindow | null = null;
let tray: Tray | null = null;
let connection: ConnectionState = "connecting";
/** How much wider the window was made for an open artifact, and the width that is asked for now. */
let stretched = 0;
let fitWidth = 0;
let fitTimer: NodeJS.Timeout | null = null;
const FIT_SETTLE_MS = 220;

function fromOurRenderer(event: IpcMainInvokeEvent): boolean {
  const ours = [win, orb].some((w) => w !== null && !w.isDestroyed() && event.sender === w.webContents);
  const url = event.senderFrame?.url.split("#")[0];
  return ours && url === rendererUrl;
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

const folders = new CodeFolders(
  path.join(app.getPath("userData"), "code-folders.json"),
  [repoRoot, path.join(process.env.LOCALAPPDATA ?? app.getPath("userData"), "VOID")],
  (id) => toMain(CHANNELS.codeChanged, id),
);
const terminals = new Terminals(
  (id, text) => toMain(CHANNELS.codeTermData, { id, text }),
  (id, code) => toMain(CHANNELS.codeTermEnd, { id, code }),
);

function toMain(channel: string, value: unknown): void {
  if (win && !win.isDestroyed()) win.webContents.send(channel, value);
}

/** Folders, files and terminals of code mode. The owner's own actions in this window, so they do not go to the API. */
function registerCode(client: ApiClient): void {
  const done = { ok: true as const, value: null };
  let asked: Promise<void> | null = null;
  const workspace = () =>
    (asked ??= client.request<{ root: string }>("GET", "/v1/files/tree").then((r) => {
      if (r.ok && r.value.root) folders.setWorkspace(r.value.root);
      else asked = null;
    }));
  const on = (channel: string, fn: (...args: unknown[]) => unknown) =>
    handle(channel, async (...args) => {
      await workspace();
      try {
        return { ok: true, value: await fn(...args) };
      } catch (e) {
        if (e instanceof InvalidInput) throw e;
        const code = (e as NodeJS.ErrnoException).code;
        const known: Record<string, string> = {
          ENOENT: "This file or folder is no longer there.",
          EACCES: "Windows does not allow this.",
          EPERM: "Windows does not allow this.",
          EBUSY: "Another program is using this file.",
          EEXIST: "There is something with this name already.",
          ENOSPC: "The disk is full.",
        };
        return { ok: false, error: (code && known[code]) || "This did not work." };
      }
    });
  on(CHANNELS.codeRecent, () => folders.folders());
  on(CHANNELS.codeMade, () => folders.made());
  on(CHANNELS.codeForget, (id) => folders.forget(id));
  on(CHANNELS.codePickFolder, () => folders.pick(win));
  on(CHANNELS.codePickFile, () => folders.pickFile(win));
  on(CHANNELS.codeOpenFolder, (id) => folders.open(id));
  on(CHANNELS.codeOpenMade, (file) => folders.openMade(file));
  on(CHANNELS.codeCreate, (name, kind) => folders.create(name, kind));
  on(CHANNELS.codeList, (id, dir) => {
    if (dir === "") folders.watch(id);
    return folders.list(id, dir);
  });
  on(CHANNELS.codeFiles, (id) => folders.files(id));
  on(CHANNELS.codeSearch, (id, query, exactCase) => folders.search(id, query, bool(exactCase, "exactCase")));
  on(CHANNELS.codeRead, (id, file) => folders.read(id, file));
  on(CHANNELS.codeWrite, (id, file, text, known) => folders.write(id, file, text, known));
  on(CHANNELS.codeMake, (id, file, dir) => folders.make(id, file, bool(dir, "dir")));
  on(CHANNELS.codeRename, (id, file, to) => folders.rename(id, file, to));
  on(CHANNELS.codeTrash, (id, file) => folders.trash(id, file).then(() => null));
  on(CHANNELS.codeReveal, (id, file) => (folders.reveal(id, file), null));
  on(CHANNELS.codeOpenOutside, (id, file) => folders.openOutside(id, file).then(() => null));
  handle(CHANNELS.codeEdit, (input) => client.request("POST", "/v1/code/edit", codeEdit(input), CODE_EDIT_TIMEOUT_MS));
  on(CHANNELS.codeShells, () => shells());
  on(CHANNELS.codeTermStart, (id, shell, cols, rows) =>
    terminals.start(id === null ? (folders.home ?? app.getPath("home")) : folders.root(id), shell, cols, rows),
  );
  on(CHANNELS.codeTermWrite, (id, text) => (terminals.write(id, text), null));
  on(CHANNELS.codeTermResize, (id, cols, rows) => (terminals.resize(id, cols, rows), null));
  on(CHANNELS.codeTermKill, (id) => (terminals.kill(id), null));
  handle(CHANNELS.zoom, async (step) => {
    if (!win) return done;
    const now = step === 0 ? 0 : win.webContents.getZoomLevel() + (step === 1 ? 0.5 : -0.5);
    win.webContents.setZoomLevel(Math.min(4, Math.max(-3, now)));
    return { ok: true, value: win.webContents.getZoomLevel() };
  });
  handle(CHANNELS.fullScreen, async () => {
    win?.setFullScreen(!win.isFullScreen());
    return { ok: true, value: Boolean(win?.isFullScreen()) };
  });
  handle(CHANNELS.press, async (key) => {
    const contents = win?.webContents;
    const press = { undo: "undo", redo: "redo", cut: "cut", copy: "copy", paste: "paste", selectAll: "selectAll" } as const;
    contents?.[press[editKey(key)]]();
    return done;
  });
  handle(CHANNELS.quit, async () => {
    win?.close();
    return done;
  });
}

function broadcast(channel: string, value: unknown): void {
  for (const w of [win, orb]) if (w && !w.isDestroyed()) w.webContents.send(channel, value);
}

function registerIpc(client: ApiClient): void {
  handle(CHANNELS.health, () => client.request("GET", "/v1/health"));
  handle(CHANNELS.capabilities, () => client.request("GET", "/v1/capabilities"));
  handle(CHANNELS.listConversations, (query) => {
    const q = searchQuery(query);
    return client.request("GET", `/v1/conversations?limit=200${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  });
  handle(CHANNELS.createConversation, () => client.request("POST", "/v1/conversations"));
  handle(CHANNELS.updateConversation, (id, patch) =>
    client.request("PATCH", `/v1/conversations/${uuid(id, "conversation id")}`, conversationPatch(patch)),
  );
  handle(CHANNELS.deleteConversation, (id) =>
    client.request("DELETE", `/v1/conversations/${uuid(id, "conversation id")}`),
  );
  handle(CHANNELS.history, (id) =>
    client.request("GET", `/v1/conversations/${uuid(id, "conversation id")}/history?limit=5000`),
  );
  handle(CHANNELS.copyText, async (text) => {
    clipboard.writeText(copyText(text));
    return { ok: true, value: null };
  });
  handle(CHANNELS.recentEvents, async () => {
    const head = await client.request<{ seq: number }>("GET", "/v1/events/head");
    if (!head.ok) return head;
    const since = Math.max(0, head.value.seq - RECENT_EVENTS);
    return client.request("GET", `/v1/events?since=${since}&limit=${RECENT_EVENTS}`);
  });
  handle(CHANNELS.sendMessage, (id, text, options) =>
    client.request("POST", `/v1/conversations/${uuid(id, "conversation id")}/messages`, {
      text: messageText(text),
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      ...(() => {
        const opts = sendOptions(options);
        return {
          model: opts.model,
          reasoning: opts.reasoning,
          spoken: opts.spoken,
          ...(opts.deep === true ? { deep: true } : {}),
          ...(opts.code ? { code: opts.code } : {}),
          ...(opts.researchModel ? { research_model: opts.researchModel } : {}),
          ...(opts.make ? { make: opts.make } : {}),
        };
      })(),
    }),
  );
  handle(CHANNELS.cancelRun, (id) => client.request("POST", `/v1/runs/${uuid(id, "run id")}/cancel`));
  handle(CHANNELS.activeRuns, () => client.request("GET", "/v1/runs"));
  handle(CHANNELS.stopAll, () => stopAll(client));
  handle(CHANNELS.audit, () => client.request("GET", "/v1/audit?limit=200"));
  handle(CHANNELS.listTools, () => client.request("GET", "/v1/tools"));
  handle(CHANNELS.factoryToolsList, () => client.request("GET", "/v1/tool-factory?limit=200"));
  handle(CHANNELS.factoryToolsPropose, (input) =>
    client.request("POST", "/v1/tool-factory/proposals", input),
  );
  handle(CHANNELS.factoryToolsReport, (id) =>
    client.request("GET", `/v1/tool-factory/${uuid(id, "tool id")}/report`),
  );
  handle(CHANNELS.factoryToolsLifecycle, (id, action, contentHash) => {
    const verb = String(action);
    if (verb !== "activate" && verb !== "pause" && verb !== "retire") {
      return Promise.resolve({ ok: false as const, error: "unknown lifecycle action" });
    }
    const body = verb === "activate" && contentHash ? { content_hash: String(contentHash) } : undefined;
    return client.request("POST", `/v1/tool-factory/${uuid(id, "tool id")}/${verb}`, body);
  });
  handle(CHANNELS.factoryToolsRollback, (name, toVersion) =>
    client.request("POST", "/v1/tool-factory/rollback", {
      name: String(name),
      to_version: Number(toVersion),
    }),
  );
  handle(CHANNELS.factoryToolsExecute, (input) => client.request("POST", "/v1/tool-factory/execute", input));
  handle(CHANNELS.skillsList, () => client.request("GET", "/v1/skills?limit=200"));
  handle(CHANNELS.skillsActivate, (id) =>
    client.request("POST", `/v1/skills/${uuid(id, "skill id")}/activate`),
  );
  handle(CHANNELS.toolPreview, (request) => {
    const r = toolRequest(request);
    return client.request("POST", "/v1/tools/preview", { tool: r.tool, args: r.args });
  });
  handle(CHANNELS.toolExecute, (request) => {
    const r = toolExecuteRequest(request);
    return client.request("POST", "/v1/tools/execute", {
      tool: r.tool,
      args: r.args,
      ...(r.approvalId ? { approval_id: r.approvalId } : {}),
    });
  });
  handle(CHANNELS.fileOpen, (file) => client.request("POST", "/v1/files/open", { path: workspacePath(file) }));
  handle(CHANNELS.fileReveal, (file) => client.request("POST", "/v1/files/reveal", { path: workspacePath(file) }));
  handle(CHANNELS.filePreview, (file) => client.request("POST", "/v1/files/preview", { path: workspacePath(file) }));
  handle(CHANNELS.fileImage, (file) => client.request("POST", "/v1/files/image", { path: workspacePath(file) }));
  handle(CHANNELS.fileVideo, (file) => client.request("POST", "/v1/files/video", { path: workspacePath(file) }));
  handle(CHANNELS.fileTree, () => client.request("GET", "/v1/files/tree"));
  handle(CHANNELS.fileWrite, (file, text) =>
    client.request("POST", "/v1/files/write", { path: workspacePath(file), text: workspaceText(text) }),
  );
  handle(CHANNELS.fileMkdir, (file) => client.request("POST", "/v1/files/mkdir", { path: workspacePath(file) }));
  handle(CHANNELS.fileRun, (file) => client.request("POST", "/v1/files/run", { path: workspacePath(file) }));
  handle(CHANNELS.folderPick, async () => {
    const options = { title: "Choose model folder", properties: ["openDirectory"] as Array<"openDirectory"> };
    const picked = win ? await dialog.showOpenDialog(win, options) : await dialog.showOpenDialog(options);
    if (picked.canceled || picked.filePaths.length === 0) return { ok: true, value: null };
    return { ok: true, value: picked.filePaths[0] };
  });
  handle(CHANNELS.personalModelsGet, () => client.request("GET", "/v1/personal/models"));
  handle(CHANNELS.personalModelsSave, (folders) => client.request("PUT", "/v1/personal/models", folders));
  handle(CHANNELS.personalModelsSearch, () => client.request("POST", "/v1/personal/models/search"));
  handle(CHANNELS.picturesGet, () => client.request("GET", "/v1/pictures"));
  handle(CHANNELS.picturesSetUp, (model, folder) =>
    client.request("POST", "/v1/pictures/setup", { model: modelName(model), folder: folderChoice(folder) }),
  );
  handle(CHANNELS.picturesMove, (model, folder, keep) =>
    client.request("POST", "/v1/pictures/move", { model: modelName(model), folder: folderChoice(folder), keep: keep === true }),
  );
  handle(CHANNELS.picturesCancel, () => client.request("POST", "/v1/pictures/cancel"));
  handle(CHANNELS.modelSuite, () => client.request("GET", "/v1/models/suite"));
  handle(CHANNELS.modelsNewest, () => client.request("GET", "/v1/models/newest", undefined, 100_000));
  handle(CHANNELS.modelChoose, (role, model) =>
    client.request("POST", "/v1/models/choose", { role: modelName(role), model: model === "" ? "" : modelName(model) }),
  );
  handle(CHANNELS.modelFetch, (model) => client.request("POST", "/v1/models/fetch", { model: modelName(model) }));
  handle(CHANNELS.modelCancel, () => client.request("POST", "/v1/models/cancel"));
  handle(CHANNELS.modelLook, (place) => client.request("POST", "/v1/models/look", { path: modelPlace(place) }));
  handle(CHANNELS.modelAdd, (place) => client.request("POST", "/v1/models/add", { path: modelPlace(place) }));
  handle(CHANNELS.modelOptimise, (models) => {
    if (!Array.isArray(models) || models.length > 60) throw new Error("invalid list of models");
    return client.request("POST", "/v1/models/optimise", { models: models.map(modelName) });
  });
  handle(CHANNELS.modelStop, () => client.request("POST", "/v1/models/stop"));
  handle(CHANNELS.modelPick, async () => {
    const options = {
      title: "Choose a model file",
      properties: ["openFile"] as Array<"openFile">,
      filters: [
        { name: "Models", extensions: ["gguf", "safetensors", "onnx", "bin"] },
        { name: "All files", extensions: ["*"] },
      ],
    };
    const picked = win ? await dialog.showOpenDialog(win, options) : await dialog.showOpenDialog(options);
    return { ok: true, value: picked.canceled ? null : (picked.filePaths[0] ?? null) };
  });
  handle(CHANNELS.modelShow, async (place) => {
    // Only what is in the list: the page cannot have any other place shown.
    const has = await client.request<SuiteOut>("GET", "/v1/models/suite");
    if (!has.ok) return has;
    if (!has.value.items.some((i) => i.path === place)) return { ok: false, error: "That model is not in the list any more." };
    shell.showItemInFolder(String(place));
    return { ok: true, value: null };
  });
  handle(CHANNELS.filePick, async () => {
    const options = {
      title: "Open file",
      properties: ["openFile", "multiSelections"] as Array<"openFile" | "multiSelections">,
    };
    const picked = win ? await dialog.showOpenDialog(win, options) : await dialog.showOpenDialog(options);
    if (picked.canceled || picked.filePaths.length === 0) return { ok: true, value: [] };
    const imported: FilePreviewOut[] = [];
    for (const file of picked.filePaths) {
      const data = await fs.promises.readFile(file);
      if (data.length > 8_000_000) return { ok: false, error: "this file is too large to attach" };
      const result = await client.request<FilePreviewOut>(
        "POST",
        "/v1/files/import",
        {
          name: path.basename(file),
          data_base64: data.toString("base64"),
        },
        60_000,
      );
      if (!result.ok) return result;
      imported.push(result.value);
    }
    return { ok: true, value: imported };
  });
  handle(CHANNELS.modelsWarm, (model) => {
    const name = typeof model === "string" && model.length <= 128 ? model : "";
    if (!name) throw new InvalidInput("model invalid");
    return client.request("POST", "/v1/models/warm", { model: name });
  });
  handle(CHANNELS.ready, () => client.request("GET", "/v1/ready"));
  handle(CHANNELS.bootModel, async (model) => {
    const name = typeof model === "string" ? model.replace(/^ollama\//, "").trim() : "";
    if (!/^[a-zA-Z0-9._:-]{1,64}$/.test(name)) throw new InvalidInput("model invalid");
    const dir = path.join(process.env.LOCALAPPDATA ?? "", "VOID");
    await fs.promises.mkdir(dir, { recursive: true });
    await fs.promises.writeFile(path.join(dir, "preferred-model.txt"), name, "utf8");
    return { ok: true, value: null };
  });
  handle(CHANNELS.approvalsList, () => client.request("GET", "/v1/approvals?limit=100"));
  handle(CHANNELS.approvalDecide, (id, approve) =>
    client.request("POST", `/v1/approvals/${uuid(id, "approval id")}/decide`, {
      approve: bool(approve, "approve"),
    }),
  );
  handle(CHANNELS.approvalRevoke, (id) =>
    client.request("POST", `/v1/approvals/${uuid(id, "approval id")}/revoke`),
  );
  handle(CHANNELS.accessGrantsList, () => client.request("GET", "/v1/access/grants"));
  handle(CHANNELS.accessAppsList, () => client.request("GET", "/v1/access/apps"));
  handle(CHANNELS.accessGrantsCreate, (app, forever) =>
    client.request("POST", "/v1/access/grants", {
      app: String(app ?? ""),
      forever: forever !== false,
    }),
  );
  handle(CHANNELS.accessGrantsRevoke, (app) =>
    client.request("DELETE", `/v1/access/grants/${encodeURIComponent(String(app ?? ""))}`),
  );
  handle(CHANNELS.accessPolicySet, (policy) =>
    client.request("PATCH", "/v1/access/policy", policy && typeof policy === "object" ? policy : {}),
  );
  handle(CHANNELS.greeting, () => client.request("GET", "/v1/greeting"));
  handle(CHANNELS.voiceStatus, () => client.request("GET", "/v1/voice/status"));
  handle(CHANNELS.voiceSpeak, (text) => client.request("POST", "/v1/voice/speak", { text: speakText(text) }));
  handle(CHANNELS.voiceStop, () => client.request("POST", "/v1/voice/stop"));
  handle(CHANNELS.voiceListenStart, () => client.request("POST", "/v1/voice/listen/start"));
  handle(CHANNELS.voiceListenStop, () => client.request("POST", "/v1/voice/listen/stop"));
  handle(CHANNELS.voiceTurn, (conversation) =>
    client.request("POST", "/v1/voice/turn", { conversation: bool(conversation, "conversation") }, VOICE_TURN_TIMEOUT_MS),
  );
  handle(CHANNELS.voiceCancel, () => client.request("POST", "/v1/voice/cancel"));
  handle(CHANNELS.voiceMute, (muted) => client.request("POST", "/v1/voice/mute", { muted: bool(muted, "muted") }));
  handle(CHANNELS.voiceLearn, (step) =>
    client.request("POST", `/v1/voice/profile/${learnStep(step)}`, undefined, VOICE_SETUP_TIMEOUT_MS),
  );
  handle(CHANNELS.voiceForget, () => client.request("DELETE", "/v1/voice/profile"));
  handle(CHANNELS.voiceAddPerson, (name) =>
    client.request("POST", "/v1/voice/voices", { name: voiceName(name) }, VOICE_SETUP_TIMEOUT_MS),
  );
  handle(CHANNELS.voiceRemovePerson, (name) =>
    client.request("DELETE", `/v1/voice/voices/${encodeURIComponent(voiceName(name))}`),
  );
  handle(CHANNELS.updatesGet, () => client.request("GET", "/v1/updates"));
  handle(CHANNELS.updatesLook, () => client.request("POST", "/v1/updates/look"));
  handle(CHANNELS.updatesChoose, (when) => client.request("POST", "/v1/updates/choose", { when: updateChoice(when) }));
  handle(CHANNELS.updatesDaily, (on) => client.request("PUT", "/v1/updates/daily", { daily: bool(on, "daily") }));
  handle(CHANNELS.updatesSeen, () => client.request("POST", "/v1/updates/seen"));
  handle(CHANNELS.companionGet, () => client.request("GET", "/v1/companion"));
  handle(CHANNELS.companionSet, (value) => client.request("PUT", "/v1/companion", preferences(value)));
  handle(CHANNELS.overview, () => client.request("GET", "/v1/overview"));
  handle(CHANNELS.noticesClear, () => client.request("POST", "/v1/notices/clear"));
  handle(CHANNELS.noticeReveal, (id) => client.request("POST", `/v1/notices/${noticeId(id)}/reveal`));
  handle(CHANNELS.memoriesList, (query, scope) => {
    const q = searchQuery(query);
    const sc = searchQuery(scope);
    const params = new URLSearchParams({ limit: "200" });
    if (q) params.set("q", q);
    if (sc) params.set("scope", sc);
    return client.request("GET", `/v1/memories?${params.toString()}`);
  });
  handle(CHANNELS.memoriesCreate, (input) => client.request("POST", "/v1/memories", input));
  handle(CHANNELS.memoriesUpdate, (id, patch) =>
    client.request("PATCH", `/v1/memories/${uuid(id, "memory id")}`, patch),
  );
  handle(CHANNELS.memoriesDelete, (id) =>
    client.request("DELETE", `/v1/memories/${uuid(id, "memory id")}`),
  );
  handle(CHANNELS.speechList, () => client.request("GET", "/v1/speech/corrections?limit=400"));
  handle(CHANNELS.speechUpdate, (id, meant) =>
    client.request("PATCH", `/v1/speech/corrections/${uuid(id, "speech id")}`, {
      meant: String(meant ?? "").trim(),
    }),
  );
  handle(CHANNELS.speechDelete, (id) =>
    client.request("DELETE", `/v1/speech/corrections/${uuid(id, "speech id")}`),
  );
  handle(CHANNELS.modelsList, () => client.request("GET", "/v1/models"));
  handle(CHANNELS.agentsList, () => client.request("GET", "/v1/agents?limit=200"));
  handle(CHANNELS.agentsPropose, (input) =>
    client.request("POST", "/v1/agents/proposals", agentProposal(input)),
  );
  handle(CHANNELS.agentsTrio, (topic) => client.request("POST", "/v1/agents/trio", { topic: trioTopic(topic) }));
  handle(CHANNELS.agentsLifecycle, (id, action) =>
    client.request("POST", `/v1/agents/${uuid(id, "agent id")}/${agentAction(action)}`),
  );
  handle(CHANNELS.agentRunsCreate, (id, input) =>
    client.request("POST", `/v1/agents/${uuid(id, "agent id")}/runs`, agentRunInput(input)),
  );
  handle(CHANNELS.agentRunsList, (definitionId) => {
    const params = new URLSearchParams({ limit: "200" });
    if (definitionId !== undefined && definitionId !== null) {
      params.set("definition_id", uuid(definitionId, "agent id"));
    }
    return client.request("GET", `/v1/agent-runs?${params.toString()}`);
  });
  handle(CHANNELS.agentRunsCancel, (id) =>
    client.request("POST", `/v1/agent-runs/${uuid(id, "agent run id")}/cancel`),
  );
  handle(CHANNELS.projectsList, () => client.request("GET", "/v1/projects?limit=200"));
  handle(CHANNELS.projectsDemo, (input) =>
    client.request("POST", "/v1/projects/demo-report", projectDemo(input)),
  );
  handle(CHANNELS.projectsLifecycle, (id, action) =>
    client.request("POST", `/v1/projects/${uuid(id, "project id")}/${projectAction(action)}`),
  );
  handle(CHANNELS.projectRunsStart, (id) =>
    // The owner pressed the button in this window, so the run does not stop to ask again.
    client.request("POST", `/v1/projects/${uuid(id, "project id")}/runs?approved=true`),
  );
  handle(CHANNELS.projectRunsList, (projectId) => {
    const params = new URLSearchParams({ limit: "200" });
    if (projectId !== undefined && projectId !== null) {
      params.set("project_id", uuid(projectId, "project id"));
    }
    return client.request("GET", `/v1/project-runs?${params.toString()}`);
  });
  handle(CHANNELS.projectRunsCancel, (id) =>
    client.request("POST", `/v1/project-runs/${uuid(id, "project run id")}/cancel`),
  );
  handle(CHANNELS.projectRunsApprove, (id, nid, approve) =>
    client.request("POST", `/v1/project-runs/${uuid(id, "project run id")}/approve/${nodeId(nid)}`, {
      approve: bool(approve, "approve"),
    }),
  );
  handle(CHANNELS.projectRunsResume, (id) =>
    client.request("POST", `/v1/project-runs/${uuid(id, "project run id")}/resume`),
  );
  handle(CHANNELS.projectSchedulesList, (id) =>
    client.request("GET", `/v1/projects/${uuid(id, "project id")}/schedules`),
  );
  handle(CHANNELS.projectSchedulesCreate, (id, input) =>
    client.request("POST", `/v1/projects/${uuid(id, "project id")}/schedules`, input),
  );
  handle(CHANNELS.projectSchedulesToggle, (id, enabled) =>
    client.request("POST", `/v1/project-schedules/${uuid(id, "schedule id")}/toggle`, {
      enabled: bool(enabled, "enabled"),
    }),
  );
  handle(CHANNELS.reportFrames, async (report) => {
    const r = frameReport(report);
    log(
      `frames view=${r.view} status=${r.status} fps=${r.avgFps} p50=${r.p50Ms}ms p95=${r.p95Ms}ms ` +
        `particles=${r.particles} quality=${r.quality} gpu="${r.gpu}"`,
    );
    return { ok: true, value: null };
  });
  handle(CHANNELS.shellInfo, async () => ({
    ok: true,
    value: { logDir, version: app.getVersion(), electron: process.versions.electron },
  }));
  handle(CHANNELS.setOrb, async (enabled) => ({ ok: true, value: setOrb(bool(enabled, "enabled")) }));
  handle(CHANNELS.orbState, async () => ({ ok: true, value: Boolean(orb) }));
  handle(CHANNELS.watchPointer, async (on) => {
    watchPointer(bool(on, "on"));
    return { ok: true, value: null };
  });
  handle(CHANNELS.showMain, async () => {
    showMain();
    return { ok: true, value: null };
  });
  handle(CHANNELS.fitWindow, async (width) => {
    fitWindow(paneWidth(width));
    return { ok: true, value: null };
  });
  handle(CHANNELS.windowMaximized, async () => ({ ok: true, value: Boolean(win?.isMaximized()) }));
  handle(CHANNELS.connectionState, async () => ({ ok: true, value: connection }));
}

const POINTER_EVERY_MS = 33;
let pointerTimer: NodeJS.Timeout | null = null;

/** Tell the main window where the pointer is while the face is showing. The position goes nowhere else. */
function watchPointer(on: boolean): void {
  if (pointerTimer) clearInterval(pointerTimer);
  pointerTimer = null;
  if (!on) return;
  let last = "";
  pointerTimer = setInterval(() => {
    if (!win || win.isDestroyed() || !win.isVisible() || win.isMinimized()) return;
    const p = screen.getCursorScreenPoint();
    const origin = win.getContentBounds();
    const point = { x: p.x - origin.x, y: p.y - origin.y };
    const key = `${point.x},${point.y}`;
    if (key === last) return;
    last = key;
    win.webContents.send(CHANNELS.pointer, point);
  }, POINTER_EVERY_MS);
}

async function stopAll(client: ApiClient): Promise<BridgeResult<unknown>> {
  const r = await client.request<{ cancelled_runs: string[] }>("POST", "/v1/runs/stop-all");
  log(r.ok ? `stop requested: ${r.value.cancelled_runs.length} run(s) cancelled` : `stop failed: ${r.error}`);
  return r;
}

const ARTIFACT_PAGE_CSP =
  "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:; media-src data:;";

/** A page the owner is working on: its own files, and nothing from the internet. */
const CODE_PAGE_CSP =
  "default-src 'none'; style-src 'unsafe-inline' void-artifact://code; script-src 'unsafe-inline' 'unsafe-eval' blob: void-artifact://code; " +
  "img-src data: blob: void-artifact://code; font-src data: void-artifact://code; media-src data: blob: void-artifact://code; " +
  "connect-src data: blob: void-artifact://code; worker-src blob: void-artifact://code;";

function artifactError(message: string, status = 400): Response {
  const safe = message.replace(/[<>&]/g, "");
  return new Response(`<!DOCTYPE html><html><body style="background:#0b0d10;color:#ddd;font-family:Segoe UI,sans-serif;padding:24px">${safe}</body></html>`, {
    status,
    headers: { "content-type": "text/html; charset=utf-8", "content-security-policy": ARTIFACT_PAGE_CSP },
  });
}

function registerArtifactProtocol(client: ApiClient): void {
  protocol.handle("void-artifact", async (request) => {
    try {
      const url = new URL(request.url);
      if (url.host === "code") {
        // A page of an open folder, with its own styles, programs and pictures beside it.
        const [, folder = "", ...rest] = url.pathname.split("/");
        const file = folders.serve(folder, decodeURIComponent(rest.join("/")));
        if (!file) return artifactError("This file cannot be shown here.", 404);
        return new Response(new Uint8Array(file.body), {
          headers: { "content-type": file.type, "content-security-policy": CODE_PAGE_CSP, "cache-control": "no-store", "access-control-allow-origin": "*" },
        });
      }
      const file = workspacePath(url.searchParams.get("path") ?? "");
      const page = await client.request<FileRenderOut>("POST", "/v1/files/render", { path: file });
      if (!page.ok) return artifactError(page.error, 404);
      return new Response(page.value.html, {
        headers: { "content-type": "text/html; charset=utf-8", "content-security-policy": ARTIFACT_PAGE_CSP },
      });
    } catch (err) {
      return artifactError(err instanceof Error ? err.message : "Could not render this artifact.", 400);
    }
  });
}

function harden(): void {
  const ses = session.defaultSession;
  ses.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
  ses.setPermissionCheckHandler(() => false);
  ses.webRequest.onBeforeRequest((details, callback) => {
    const allowed =
      details.url.startsWith("file://") ||
      details.url.startsWith("devtools://") ||
      details.url.startsWith("void-artifact://");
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

const WEB_PREFERENCES = {
  preload: path.join(__dirname, "preload.js"),
  contextIsolation: true,
  sandbox: true,
  nodeIntegration: false,
  nodeIntegrationInWorker: false,
  webSecurity: true,
  allowRunningInsecureContent: false,
  spellcheck: false,
  devTools: !app.isPackaged,
} as const;

function watchRenderer(window: BrowserWindow, name: string): void {
  const wc = window.webContents;
  wc.on("preload-error", (_e, file, error) => log(`${name} preload failed (${file}): ${error.message}`));
  wc.on("did-fail-load", (_e, code, description, url) => log(`${name} load failed ${code} ${description} ${url}`));
  wc.on("render-process-gone", (_e, details) => log(`${name} renderer gone: ${details.reason}`));
  wc.on("console-message", (event) => {
    if (event.level === "error" || event.level === "warning") log(`${name} ${event.level}: ${event.message}`);
  });
}

const DEFAULT_WIDTH = 1680;
const DEFAULT_HEIGHT = 860;
const MIN_WIDTH = 1080;
const MIN_HEIGHT = 640;

/** The smallest useful window. A screen smaller than that, or strongly scaled, gets one of its own size. */
function floorSize(area: { width: number; height: number }): { width: number; height: number } {
  return {
    width: Math.min(MIN_WIDTH, Math.max(640, area.width)),
    height: Math.min(MIN_HEIGHT, Math.max(480, area.height)),
  };
}

/** Right click: the usual copy and paste, wherever there is text. */
function addContextMenu(contents: Electron.WebContents): void {
  contents.on("context-menu", async (_e, p) => {
    const can = p.editFlags;
    const items: Electron.MenuItemConstructorOptions[] = [];
    if (p.linkURL.startsWith("https://"))
      items.push(
        { label: "Open link", click: () => void shell.openExternal(p.linkURL) },
        { label: "Copy link", click: () => clipboard.writeText(p.linkURL) },
        { type: "separator" },
      );
    if (p.mediaType === "image")
      items.push({ label: "Copy picture", click: () => contents.copyImageAt(p.x, p.y) }, { type: "separator" });
    if (p.isEditable)
      items.push(
        { label: "Undo", role: "undo", enabled: can.canUndo },
        { label: "Redo", role: "redo", enabled: can.canRedo },
        { type: "separator" },
        { label: "Cut", role: "cut", enabled: can.canCut },
        { label: "Copy", role: "copy", enabled: can.canCopy },
        { label: "Paste", role: "pasteAndMatchStyle" },
        { type: "separator" },
      );
    else if (p.selectionText.trim()) items.push({ label: "Copy", role: "copy" });
    else {
      // Nothing is marked: offer the whole message or block of code under the pointer.
      const at = `document.elementFromPoint(${Math.round(p.x)}, ${Math.round(p.y)})?.closest(".code-block pre, .message .bubble")`;
      const text: unknown = await contents.executeJavaScript(`${at}?.innerText ?? ""`).catch(() => "");
      if (typeof text === "string" && text.trim()) items.push({ label: "Copy this", click: () => clipboard.writeText(text.trim()) });
    }
    items.push({ label: "Select all", role: "selectAll" });
    Menu.buildFromTemplate(items).popup();
  });
}

function createWindow(): BrowserWindow {
  const area = screen.getPrimaryDisplay().workAreaSize;
  const floor = floorSize(area);
  const window = new BrowserWindow({
    width: Math.max(floor.width, Math.min(DEFAULT_WIDTH, area.width)),
    height: Math.max(floor.height, Math.min(DEFAULT_HEIGHT, area.height)),
    minWidth: floor.width,
    minHeight: floor.height,
    backgroundColor: "#000000",
    title: "V.O.I.D.",
    icon: path.join(assets, process.platform === "win32" ? "void.ico" : "icon.png"),
    show: false,
    // Hide the default chrome strip; Windows draws black min/max/close over the app topbar.
    titleBarStyle: "hidden",
    ...(process.platform === "win32"
      ? {
          titleBarOverlay: {
            color: "#000000",
            symbolColor: "#ececec",
            height: 44,
          },
        }
      : {}),
    webPreferences: WEB_PREFERENCES,
  });
  window.once("ready-to-show", () => window.show());
  addContextMenu(window.webContents);
  const sendMax = () => {
    if (!window.isDestroyed()) window.webContents.send(CHANNELS.maximized, window.isMaximized());
  };
  window.on("maximize", sendMax);
  window.on("unmaximize", () => {
    sendMax();
    applyFit();
  });
  const applyFloor = () => {
    if (window.isDestroyed() || window.isMaximized()) return;
    const bounds = window.getBounds();
    const next = floorSize(screen.getDisplayMatching(bounds).workAreaSize);
    window.setMinimumSize(next.width, next.height);
    if (bounds.width < next.width || bounds.height < next.height) {
      window.setBounds({
        ...bounds,
        width: Math.max(bounds.width, next.width),
        height: Math.max(bounds.height, next.height),
      });
    }
  };
  window.on("will-resize", (event, nextBounds) => {
    const floorNow = floorSize(screen.getDisplayMatching(nextBounds).workAreaSize);
    if (nextBounds.width < floorNow.width || nextBounds.height < floorNow.height) event.preventDefault();
  });
  // Only when a move is over: changing the window in the middle of a drag would make it stutter.
  window.on("moved", applyFloor);
  window.on("unmaximize", applyFloor);
  watchRenderer(window, "main");
  // The main window is the app: closing it quits, which tells dev.ps1 to stop the API.
  window.webContents.on("did-navigate", () => watchPointer(false));
  // Code mode has changes that are not saved. Closing must never lose them without a word.
  window.webContents.on("will-prevent-unload", (event) => {
    const choice = dialog.showMessageBoxSync(window, {
      type: "warning",
      title: "V.O.I.D.",
      message: "Some files in Code are not saved.",
      buttons: ["Save and close", "Close without saving", "Cancel"],
      defaultId: 0,
      cancelId: 2,
      noLink: true,
    });
    if (choice === 1) event.preventDefault();
    else if (choice === 0) window.webContents.send(CHANNELS.codeSaveAll);
  });
  window.on("closed", () => {
    win = null;
    watchPointer(false);
    app.quit();
  });
  void window.loadFile(rendererIndex);
  return window;
}

const ORB_SIZE = 300;

function setOrb(enabled: boolean): boolean {
  if (enabled && !orb) {
    const area = screen.getPrimaryDisplay().workArea;
    orb = new BrowserWindow({
      width: ORB_SIZE,
      height: ORB_SIZE,
      x: area.x + area.width - ORB_SIZE - 24,
      y: area.y + area.height - ORB_SIZE - 24,
      frame: false,
      transparent: true,
      backgroundColor: "#00000000",
      resizable: false,
      maximizable: false,
      fullscreenable: false,
      skipTaskbar: true,
      alwaysOnTop: true,
      hasShadow: false,
      title: "V.O.I.D. ambient orb",
      show: false,
      webPreferences: WEB_PREFERENCES,
    });
    // Windows DWM: keep the chrome fully see-through so only the mesh shows.
    orb.setBackgroundColor("#00000000");
    orb.setAlwaysOnTop(true, "floating");
    orb.once("ready-to-show", () => orb?.showInactive());
    watchRenderer(orb, "orb");
    orb.on("closed", () => {
      orb = null;
      broadcast(CHANNELS.orb, false);
      refreshTray();
    });
    void orb.loadFile(rendererIndex, { hash: "orb" });
  } else if (!enabled && orb) {
    orb.close();
  }
  const state = enabled;
  broadcast(CHANNELS.orb, state);
  refreshTray();
  return state;
}

function showMain(): void {
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
}

/** Room for one more pane. Closing one and opening the next within a moment does not make the window jump. */
function fitWindow(width: number): void {
  fitWidth = width;
  if (fitTimer) clearTimeout(fitTimer);
  fitTimer = setTimeout(applyFit, width ? 0 : FIT_SETTLE_MS);
}

/** What the window was asked to be, and what Windows made of it. At 125% the two differ by a pixel, and handing the
 * rounded one on each time would let the window grow with every file that is opened. */
let placed: { asked: Electron.Rectangle; got: Electron.Rectangle } | null = null;

function place(window: BrowserWindow, asked: Electron.Rectangle): void {
  window.setBounds(asked);
  placed = { asked, got: window.getBounds() };
}

function whereItIs(window: BrowserWindow): Electron.Rectangle {
  const now = window.getBounds();
  if (!placed) return now;
  const { asked, got } = placed;
  const untouched = now.x === got.x && now.y === got.y && now.width === got.width && now.height === got.height;
  return untouched ? asked : now;
}

function applyFit(): void {
  fitTimer = null;
  if (!win || win.isDestroyed() || win.isMinimized() || win.isMaximized() || win.isFullScreen()) return;
  const now = whereItIs(win);
  const area = screen.getDisplayMatching(now).workArea;
  if (!fitWidth) {
    if (!stretched) return;
    const least = floorSize(area).width;
    const width = Math.max(least, now.width - stretched);
    stretched = 0;
    place(win, { x: now.x + (now.width - width), y: now.y, width, height: now.height });
    return;
  }
  const width = Math.min(area.width, fitWidth);
  if (now.width >= width) return;
  const more = width - now.width;
  stretched += more;
  const x = Math.min(Math.max(now.x - more, area.x), area.x + area.width - width);
  place(win, { x, y: now.y, width, height: now.height });
}

let trayClient: ApiClient | null = null;

function refreshTray(): void {
  if (!tray) return;
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: "Show V.O.I.D.", click: showMain },
      { label: "Ambient orb", type: "checkbox", checked: orb !== null, click: (item) => setOrb(item.checked) },
      { type: "separator" },
      { label: "Stop all runs", click: () => trayClient && void stopAll(trayClient) },
      { type: "separator" },
      { label: "Quit V.O.I.D.", click: () => app.quit() },
    ]),
  );
}

function createTray(client: ApiClient): void {
  trayClient = client;
  tray = new Tray(nativeImage.createFromPath(path.join(assets, "tray.png")));
  tray.setToolTip("V.O.I.D.");
  tray.on("click", showMain);
  refreshTray();
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", showMain);
  app.whenReady().then(() => {
    if (token.length < 32) {
      log("VOID_API_TOKEN missing — relaunching via scripts/launch.ps1 (pin or direct VOID.exe)");
      relaunchFullStack();
      app.exit(0);
      return;
    }
    harden();
    Menu.setApplicationMenu(null);
    const client = new ApiClient(apiBase, token);
    registerArtifactProtocol(client);
    registerIpc(client);
    registerCode(client);
    win = createWindow();
    createTray(client);
    // Ambient orb always opens with the app (same persona animation + Talk).
    setOrb(true);
    const stopIcon = tray ? applyStaticIcon(assets, win, tray) : () => undefined;
    const stream = new EventStream(
      apiBase,
      token,
      (frame) => broadcast(CHANNELS.event, frame),
      (state) => {
        connection = state;
        broadcast(CHANNELS.connection, state);
      },
    );
    win.webContents.once("did-finish-load", async () => {
      const head = await client.request<{ seq: number }>("GET", "/v1/events/head");
      stream.start(head.ok ? head.value.seq : 0);
    });
    app.on("before-quit", () => {
      terminals.close();
      folders.close();
      stream.stop();
      stopIcon();
      tray?.destroy();
      // The small brain closes after this and refreshes the menu of the tray, which is gone by then.
      tray = null;
    });
  });
  app.on("window-all-closed", () => app.quit());
}
