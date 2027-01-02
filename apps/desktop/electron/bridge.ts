import type {
  AgentDefinition,
  AgentProposalIn,
  AgentRunIn,
  AgentRunRecord,
  Approval,
  AuditRecord,
  Capabilities,
  CompanionOut,
  Conversation,
  ConversationPatch,
  EventFrame,
  FileOpenOut,
  FilePreviewOut,
  FileRevealOut,
  GreetingOut,
  Health,
  ImageOut,
  PicturesOut,
  LookOut,
  SuiteOut,
  NewestOut,
  ModelWarmOut,
  ReadyOut,
  ListenOut,
  MemoryCreateIn,
  MemoryItem,
  MemoryPatchIn,
  ModelCatalogOut,
  NoticeTextOut,
  OverviewOut,
  Preferences,
  ProjectPlan,
  ProjectRunRecord,
  ProjectSchedule,
  ProjectScheduleIn,
  Run,
  StopOut,
  SubmitOut,
  SkillDefinition,
  ToolDefinition,
  ToolInfoOut,
  ToolOutcomeOut,
  ToolPreviewOut,
  ToolTestReport,
  TurnOut,
  VoiceActionOut,
  VoiceStatusOut,
  VoidEvent,
  UpdatesOut,
} from "@void/contracts";

export type { FilePreviewOut };

export type FileTreeEntry = { path: string; name: string; kind: "file" | "dir" };
export type FileTreeOut = { root: string; entries: FileTreeEntry[] };

/**
 * A folder that is open in Code. Files are named by its id and their path below it. `inWorkspace` is where it is in
 * V.O.I.D.'s workspace, or null when it is elsewhere on this PC.
 */
export type CodeFolder = { id: string; name: string; path: string; readOnly: boolean; inWorkspace: string | null };
export type CodeEntry = { name: string; path: string; dir: boolean };
/** `text` is null for what cannot be edited here; `why` says so. `changed` is when the file last changed. */
export type CodeFile = { text: string | null; changed: number; why: string | null };
export type CodeHit = { path: string; line: number; column: number; text: string; at: number };
export type CodeKind = "empty" | "web" | "python" | "node";
/** Something V.O.I.D. made, by its path in the workspace. */
export type CodeMade = { path: string; changed: number };
/** What the keyboard would do to the text field that has the focus. */
export type EditKey = "undo" | "redo" | "cut" | "copy" | "paste" | "selectAll";
/** A folder with the files that belong together in it, the main one first. */
export type CodeOpened = { folder: CodeFolder; main: string | null; files: string[] };
export type ShellChoice = { id: string; label: string; file: string; args: string[] };
export type CodeEditIn = { path: string; text: string; from: number; to: number; ask: string; model: string };
/** What the chat is told about the open editor. */
export type CodeContext = { folder: string; files: string[]; path: string | null; text: string | null; selected: string | null };

/** Code mode. Nothing here goes through the API: folders and terminals belong to this window. */
export interface CodeBridge {
  recent(): Promise<BridgeResult<CodeFolder[]>>;
  /** The newest things V.O.I.D. made, newest first. */
  made(): Promise<BridgeResult<CodeMade[]>>;
  forget(folder: string): Promise<BridgeResult<CodeFolder[]>>;
  pickFolder(): Promise<BridgeResult<CodeFolder | null>>;
  pickFile(): Promise<BridgeResult<CodeOpened | null>>;
  openFolder(folder: string): Promise<BridgeResult<CodeFolder>>;
  /** Something V.O.I.D. made, by its path in the workspace, with everything that belongs to it. */
  openMade(path: string): Promise<BridgeResult<CodeOpened>>;
  create(name: string, kind: CodeKind): Promise<BridgeResult<CodeOpened>>;
  list(folder: string, path: string): Promise<BridgeResult<CodeEntry[]>>;
  files(folder: string): Promise<BridgeResult<string[]>>;
  search(folder: string, query: string, exactCase: boolean): Promise<BridgeResult<CodeHit[]>>;
  read(folder: string, path: string): Promise<BridgeResult<CodeFile>>;
  write(folder: string, path: string, text: string, known: number | null): Promise<BridgeResult<{ changed: number; conflict: boolean }>>;
  make(folder: string, path: string, dir: boolean): Promise<BridgeResult<string>>;
  rename(folder: string, path: string, to: string): Promise<BridgeResult<string>>;
  trash(folder: string, path: string): Promise<BridgeResult<null>>;
  reveal(folder: string, path: string): Promise<BridgeResult<null>>;
  openOutside(folder: string, path: string): Promise<BridgeResult<null>>;
  /** Asks the local model to change part of a file. Gives back the new lines; nothing is written. */
  edit(input: CodeEditIn): Promise<BridgeResult<{ text: string }>>;
  onChanged(listener: (folder: string) => void): () => void;
  /** The window is about to close and the owner wants to keep the changes. */
  onSaveAll(listener: () => void): () => void;
  shells(): Promise<BridgeResult<ShellChoice[]>>;
  startTerminal(folder: string | null, shell: string | null, cols: number, rows: number): Promise<BridgeResult<{ id: string; label: string }>>;
  writeTerminal(id: string, text: string): Promise<BridgeResult<null>>;
  resizeTerminal(id: string, cols: number, rows: number): Promise<BridgeResult<null>>;
  killTerminal(id: string): Promise<BridgeResult<null>>;
  onTerminal(listener: (data: { id: string; text: string }) => void): () => void;
  onTerminalEnd(listener: (end: { id: string; code: number }) => void): () => void;
}
export type FileRunOut = { ok: boolean; code: number; stdout: string; stderr: string; name: string };
export type PersonalModelsOut = {
  instruction: string;
  folders: { kind: string; path: string; exists: boolean; hint: string }[];
  candidates: string[];
  suggested?: Record<string, string>;
  restart_required?: boolean;
};

export type SpeechCorrection = {
  id: string;
  heard: string;
  meant: string;
  hits: number;
  source: string;
  updated_at: string;
};

export type ToolFactoryProposeIn = {
  name: string;
  description: string;
  effect_class?: string;
  sandbox_profile?: string;
  license_ref?: string;
  source_hint?: string;
};

export type ToolFactoryProposeOut = {
  definition: ToolDefinition;
  report: ToolTestReport | null;
};

export type ToolFactoryExecuteIn = {
  name: string;
  args: Record<string, unknown>;
};

export type ConnectionState = "connecting" | "connected" | "reconnecting";

/** Failures crossing the bridge carry a safe message only; never a token or a stack trace. */
export type BridgeResult<T> = { ok: true; value: T } | { ok: false; error: string; status?: number };

/** Renderer frame-time summary, written to the desktop log. Numbers only. */
export interface FrameReport {
  view: "main" | "orb";
  status: string;
  avgFps: number;
  p50Ms: number;
  p95Ms: number;
  particles: number;
  quality: number;
  gpu: string;
}

/** "Picture" or "Video" is on beside the message box: the text describes what to make. Empty or 0: left open. */
export interface MakeOptions {
  kind: "picture" | "video";
  model: string;
  shape: Shape;
  seconds: number;
  quick: boolean;
}
export const SHAPES = ["", "square", "photo", "wide", "banner", "portrait", "tall", "screen"] as const;
export type Shape = (typeof SHAPES)[number];

export interface SendOptions {
  model: string;
  reasoning: boolean;
  /** Said aloud: the reply is kept short enough to be read out. */
  spoken: boolean;
  /** Composer Deep selected — research first; label must show Deep even when spoken. */
  deep?: boolean;
  /** Deep: look things up with this model, then answer with `model`. */
  researchModel?: string | null;
  /** Code mode: what is open in the editor. */
  code?: CodeContext | null;
  make?: MakeOptions | null;
}

export interface ToolRequest {
  tool: string;
  args: Record<string, unknown>;
}

export interface ToolExecuteRequest extends ToolRequest {
  approvalId?: string | null;
}

export interface ShellInfo {
  logDir: string;
  version: string;
  electron: string;
}

/** The only surface the sandboxed renderer can reach, exposed as `window.void`. */
/** Relative to this window's content, on whichever monitor the pointer is. */
export interface PointerPosition {
  x: number;
  y: number;
}

export interface VoidBridge {
  health(): Promise<BridgeResult<Health>>;
  capabilities(): Promise<BridgeResult<Capabilities>>;
  /** All conversations, or those whose title or messages contain `query`. */
  listConversations(query?: string): Promise<BridgeResult<Conversation[]>>;
  createConversation(): Promise<BridgeResult<Conversation>>;
  updateConversation(conversationId: string, patch: ConversationPatch): Promise<BridgeResult<Conversation>>;
  deleteConversation(conversationId: string): Promise<BridgeResult<null>>;
  history(conversationId: string): Promise<BridgeResult<VoidEvent[]>>;
  recentEvents(): Promise<BridgeResult<VoidEvent[]>>;
  sendMessage(conversationId: string, text: string, options: SendOptions): Promise<BridgeResult<SubmitOut>>;
  /** The renderer has no clipboard permission; the main process writes plain text for it. */
  copyText(text: string): Promise<BridgeResult<null>>;
  cancelRun(runId: string): Promise<BridgeResult<Run>>;
  activeRuns(): Promise<BridgeResult<Run[]>>;
  stopAll(): Promise<BridgeResult<StopOut>>;
  audit(): Promise<BridgeResult<AuditRecord[]>>;
  listTools(): Promise<BridgeResult<ToolInfoOut[]>>;
  previewTool(request: ToolRequest): Promise<BridgeResult<ToolPreviewOut>>;
  executeTool(request: ToolExecuteRequest): Promise<BridgeResult<ToolOutcomeOut>>;
  listFactoryTools(): Promise<BridgeResult<ToolDefinition[]>>;
  proposeFactoryTool(input: ToolFactoryProposeIn): Promise<BridgeResult<ToolFactoryProposeOut>>;
  factoryToolReport(toolId: string): Promise<BridgeResult<ToolTestReport | null>>;
  factoryToolLifecycle(
    toolId: string,
    action: "activate" | "pause" | "retire",
    contentHash?: string | null,
  ): Promise<BridgeResult<ToolDefinition>>;
  rollbackFactoryTool(name: string, toVersion: number): Promise<BridgeResult<ToolDefinition>>;
  executeFactoryTool(input: ToolFactoryExecuteIn): Promise<BridgeResult<Record<string, unknown>>>;
  listSkills(): Promise<BridgeResult<SkillDefinition[]>>;
  activateSkill(skillId: string): Promise<BridgeResult<SkillDefinition>>;
  /** Open one of V.O.I.D.'s own files; `path` is relative to its workspace and checked by the API. */
  openFile(path: string): Promise<BridgeResult<FileOpenOut>>;
  revealFile(path: string): Promise<BridgeResult<FileRevealOut>>;
  previewFile(path: string): Promise<BridgeResult<FilePreviewOut>>;
  workspaceImage(path: string): Promise<BridgeResult<ImageOut>>;
  workspaceVideo(path: string): Promise<BridgeResult<ImageOut>>;
  listWorkspace(): Promise<BridgeResult<FileTreeOut>>;
  writeFile(path: string, text: string): Promise<BridgeResult<FilePreviewOut>>;
  makeFolder(path: string): Promise<BridgeResult<FileRevealOut>>;
  runFile(path: string): Promise<BridgeResult<FileRunOut>>;
  code: CodeBridge;
  /** Larger, smaller, or back to normal (0). */
  zoom(step: number): Promise<BridgeResult<number>>;
  toggleFullScreen(): Promise<BridgeResult<boolean>>;
  /** For the menus: the same as the key, in whatever has the focus. */
  press(key: EditKey): Promise<BridgeResult<null>>;
  quit(): Promise<BridgeResult<null>>;
  pickFiles(): Promise<BridgeResult<FilePreviewOut[]>>;
  pickFolder(): Promise<BridgeResult<string | null>>;
  personalModels(): Promise<BridgeResult<PersonalModelsOut>>;
  savePersonalModels(folders: Record<string, string>): Promise<BridgeResult<PersonalModelsOut>>;
  searchPersonalModels(): Promise<BridgeResult<PersonalModelsOut>>;
  /** The picture and video models and their engine: what is there, what is missing, where it could live. */
  pictures(): Promise<BridgeResult<PicturesOut>>;
  /** Fetch what is missing. An empty folder leaves the choice to V.O.I.D. */
  setUpPictures(model: string, folder: string): Promise<BridgeResult<PicturesOut>>;
  /** Bring the model into V.O.I.D.'s own folder. */
  movePictures(model: string, folder: string, keep: boolean): Promise<BridgeResult<PicturesOut>>;
  cancelPictures(): Promise<BridgeResult<PicturesOut>>;
  /** Which language model does what on this PC, and which others are worth having. */
  modelSuite(): Promise<BridgeResult<SuiteOut>>;
  /** Models newer than V.O.I.D. was tried with. Asks Ollama's library, at most once a day. */
  newestModels(): Promise<BridgeResult<NewestOut>>;
  /** An empty model leaves this work to V.O.I.D. */
  chooseModel(role: string, model: string): Promise<BridgeResult<SuiteOut>>;
  fetchModel(model: string): Promise<BridgeResult<SuiteOut>>;
  cancelFetch(): Promise<BridgeResult<SuiteOut>>;
  /** What kind of model lies at a place on this PC. Nothing is changed. */
  lookAtModel(path: string): Promise<BridgeResult<LookOut>>;
  addModel(path: string): Promise<BridgeResult<SuiteOut>>;
  /** Try models out on this PC and keep what suits each best. None named: all of them. */
  optimiseModels(models: string[]): Promise<BridgeResult<SuiteOut>>;
  /** Stop adding or optimising. */
  stopModelWork(): Promise<BridgeResult<SuiteOut>>;
  pickModelFile(): Promise<BridgeResult<string | null>>;
  /** Show the file of a model from the list in Explorer. */
  showModel(path: string): Promise<BridgeResult<null>>;
  /** Where a file that was dropped on the window lies. "" when it is not a file of this PC. */
  pathOf(file: File): string;
  /** Load a local model into VRAM now (Deep cold start from USB otherwise takes minutes). */
  warmModel(model: string): Promise<BridgeResult<ModelWarmOut>>;
  /** Remember which model to warm on the next boot. */
  setBootModel(model: string): Promise<BridgeResult<null>>;
  /** Whether chat and speech models are warm; desktop shows a loading screen until ready. */
  ready(): Promise<BridgeResult<ReadyOut>>;
  listApprovals(): Promise<BridgeResult<Approval[]>>;
  decideApproval(approvalId: string, approve: boolean): Promise<BridgeResult<Approval>>;
  revokeApproval(approvalId: string): Promise<BridgeResult<Approval>>;
  /** Forever app access grants (Permissions tab). */
  listAccessGrants(): Promise<BridgeResult<Array<{ app: string; forever: boolean; granted_at: number }>>>;
  listAccessApps(): Promise<
    BridgeResult<{
      policy: {
        require_grant: boolean;
        focus_only_when_asked: boolean;
        never_interrupt_fullscreen: boolean;
      };
      apps: Array<{ name: string; granted: boolean; granted_at: number; missing?: boolean; group: string }>;
      /** Kinds of apps in the order they are shown. The last one holds what fits no other. */
      groups: Array<{ id: string; label: string; hint: string }>;
      granted_count: number;
      installed_count: number;
      granted_names: string[];
    }>
  >;
  grantAccess(app: string, forever?: boolean): Promise<BridgeResult<{ app: string; forever: boolean; granted_at: number }>>;
  revokeAccess(app: string): Promise<BridgeResult<{ revoked: boolean; app: string }>>;
  setAccessPolicy(policy: {
    require_grant?: boolean;
    focus_only_when_asked?: boolean;
    never_interrupt_fullscreen?: boolean;
  }): Promise<
    BridgeResult<{
      require_grant: boolean;
      focus_only_when_asked: boolean;
      never_interrupt_fullscreen: boolean;
    }>
  >;
  /** The words a new chat or a voice conversation opens with. */
  greeting(): Promise<BridgeResult<GreetingOut>>;
  voiceStatus(): Promise<BridgeResult<VoiceStatusOut>>;
  speak(text: string): Promise<BridgeResult<VoiceActionOut>>;
  stopSpeaking(): Promise<BridgeResult<VoiceActionOut>>;
  listenStart(): Promise<BridgeResult<VoiceActionOut>>;
  listenStop(): Promise<BridgeResult<ListenOut>>;
  /** Hands-free: resolves when the owner pauses, after a silence, or when cancelled. */
  /** Listen until the owner pauses. In a conversation the microphone then stays open, so talking interrupts the reply. */
  voiceTurn(conversation: boolean): Promise<BridgeResult<TurnOut>>;
  voiceCancel(): Promise<BridgeResult<VoiceActionOut>>;
  setMuted(muted: boolean): Promise<BridgeResult<VoiceStatusOut>>;
  /**
   * Voice test, in order: "owner" (read the passage), "commands" (say the orders), "own" (V.O.I.D. hears itself),
   * "stoptest" (talk over V.O.I.D.). "finish" is the Done button for a read in progress.
   */
  voiceLearn(step: "owner" | "commands" | "own" | "stoptest" | "who" | "finish"): Promise<BridgeResult<VoiceStatusOut>>;
  voiceForget(): Promise<BridgeResult<VoiceStatusOut>>;
  /** Add another allowed person: they read aloud for about a minute. */
  voiceAddPerson(name: string): Promise<BridgeResult<VoiceStatusOut>>;
  voiceRemovePerson(name: string): Promise<BridgeResult<VoiceStatusOut>>;
  updates(): Promise<BridgeResult<UpdatesOut>>;
  lookForUpdates(): Promise<BridgeResult<UpdatesOut>>;
  /** Fetches a new version, and has it installed once V.O.I.D. is closed. */
  chooseUpdate(when: "now" | "close" | "later"): Promise<BridgeResult<UpdatesOut>>;
  lookForUpdatesDaily(on: boolean): Promise<BridgeResult<UpdatesOut>>;
  updateSeen(): Promise<BridgeResult<UpdatesOut>>;
  companion(): Promise<BridgeResult<CompanionOut>>;
  setCompanion(preferences: Preferences): Promise<BridgeResult<CompanionOut>>;
  /** Read one notification. Until this is called only its app is known. */
  revealNotice(id: number): Promise<BridgeResult<NoticeTextOut>>;
  /** Empty V.O.I.D.'s own list; the Windows notification centre is not touched. */
  clearNotices(): Promise<BridgeResult<CompanionOut>>;
  /** Chats, tasks, runs and schedules in one answer. Screens share it through `overview.ts`. */
  overview(): Promise<BridgeResult<OverviewOut>>;
  listMemories(query?: string, scope?: string): Promise<BridgeResult<MemoryItem[]>>;
  createMemory(input: MemoryCreateIn): Promise<BridgeResult<MemoryItem>>;
  updateMemory(memoryId: string, patch: MemoryPatchIn): Promise<BridgeResult<MemoryItem>>;
  deleteMemory(memoryId: string): Promise<BridgeResult<null>>;
  listSpeechCorrections(): Promise<BridgeResult<SpeechCorrection[]>>;
  updateSpeechCorrection(id: string, meant: string): Promise<BridgeResult<SpeechCorrection>>;
  deleteSpeechCorrection(id: string): Promise<BridgeResult<null>>;
  listModels(): Promise<BridgeResult<ModelCatalogOut>>;
  listAgents(): Promise<BridgeResult<AgentDefinition[]>>;
  proposeAgent(input: AgentProposalIn): Promise<BridgeResult<AgentDefinition>>;
  proposeTrio(topic: string): Promise<BridgeResult<AgentDefinition[]>>;
  agentLifecycle(
    agentId: string,
    action: "activate" | "pause" | "retire",
  ): Promise<BridgeResult<AgentDefinition>>;
  createAgentRun(agentId: string, input: AgentRunIn): Promise<BridgeResult<AgentRunRecord>>;
  listAgentRuns(definitionId?: string): Promise<BridgeResult<AgentRunRecord[]>>;
  cancelAgentRun(runId: string): Promise<BridgeResult<AgentRunRecord>>;
  listProjects(): Promise<BridgeResult<ProjectPlan[]>>;
  createDemoProject(
    input:
      | string
      | {
          topic: string;
          guidelines?: string;
          name?: string;
          online?: boolean;
          depth?: string;
          saves?: string[];
        },
  ): Promise<BridgeResult<ProjectPlan>>;
  projectLifecycle(projectId: string, action: "activate" | "pause" | "archive"): Promise<BridgeResult<ProjectPlan>>;
  startProjectRun(projectId: string): Promise<BridgeResult<ProjectRunRecord>>;
  listProjectRuns(projectId?: string): Promise<BridgeResult<ProjectRunRecord[]>>;
  cancelProjectRun(runId: string): Promise<BridgeResult<ProjectRunRecord>>;
  approveProjectNode(runId: string, nodeId: string, approve: boolean): Promise<BridgeResult<ProjectRunRecord>>;
  resumeProjectRun(runId: string): Promise<BridgeResult<ProjectRunRecord>>;
  listProjectSchedules(projectId: string): Promise<BridgeResult<ProjectSchedule[]>>;
  createProjectSchedule(projectId: string, input: ProjectScheduleIn): Promise<BridgeResult<ProjectSchedule>>;
  toggleProjectSchedule(scheduleId: string, enabled: boolean): Promise<BridgeResult<ProjectSchedule>>;
  reportFrames(report: FrameReport): Promise<BridgeResult<null>>;
  shellInfo(): Promise<BridgeResult<ShellInfo>>;
  setOrb(enabled: boolean): Promise<BridgeResult<boolean>>;
  orbState(): Promise<BridgeResult<boolean>>;
  showMain(): Promise<BridgeResult<null>>;
  /** Make the window at least this wide, growing to the left first; 0 gives the added width back. */
  fitWindow(width: number): Promise<BridgeResult<null>>;
  windowMaximized(): Promise<BridgeResult<boolean>>;
  onMaximized(listener: (maxed: boolean) => void): () => void;
  /** Current event-stream state; later changes arrive through onConnection. */
  connectionState(): Promise<BridgeResult<ConnectionState>>;
  onEvent(listener: (frame: EventFrame) => void): () => void;
  onConnection(listener: (state: ConnectionState) => void): () => void;
  onOrb(listener: (enabled: boolean) => void): () => void;
  /** Ask for the pointer's position, which the face looks at. Off unless the face is showing. */
  watchPointer(on: boolean): Promise<BridgeResult<null>>;
  onPointer(listener: (point: PointerPosition) => void): () => void;
}

export const CHANNELS = {
  health: "void:health",
  capabilities: "void:capabilities",
  listConversations: "void:conversations:list",
  createConversation: "void:conversations:create",
  updateConversation: "void:conversations:update",
  deleteConversation: "void:conversations:delete",
  history: "void:conversations:history",
  recentEvents: "void:events:recent",
  sendMessage: "void:messages:send",
  copyText: "void:clipboard:write",
  cancelRun: "void:runs:cancel",
  activeRuns: "void:runs:active",
  stopAll: "void:runs:stop-all",
  audit: "void:audit:list",
  listTools: "void:tools:list",
  toolPreview: "void:tools:preview",
  toolExecute: "void:tools:execute",
  factoryToolsList: "void:tool-factory:list",
  factoryToolsPropose: "void:tool-factory:propose",
  factoryToolsReport: "void:tool-factory:report",
  factoryToolsLifecycle: "void:tool-factory:lifecycle",
  factoryToolsRollback: "void:tool-factory:rollback",
  factoryToolsExecute: "void:tool-factory:execute",
  skillsList: "void:skills:list",
  skillsActivate: "void:skills:activate",
  fileOpen: "void:files:open",
  fileImage: "void:files:image",
  fileReveal: "void:files:reveal",
  filePreview: "void:files:preview",
  fileTree: "void:files:tree",
  fileWrite: "void:files:write",
  codeRecent: "void:code:recent",
  codeMade: "void:code:made",
  codeSaveAll: "void:code:save-all",
  codeForget: "void:code:forget",
  codePickFolder: "void:code:pick-folder",
  codePickFile: "void:code:pick-file",
  codeOpenFolder: "void:code:open-folder",
  codeOpenMade: "void:code:open-made",
  codeCreate: "void:code:create",
  codeList: "void:code:list",
  codeFiles: "void:code:files",
  codeSearch: "void:code:search",
  codeRead: "void:code:read",
  codeWrite: "void:code:write",
  codeMake: "void:code:make",
  codeRename: "void:code:rename",
  codeTrash: "void:code:trash",
  codeReveal: "void:code:reveal",
  codeOpenOutside: "void:code:open-outside",
  codeEdit: "void:code:edit",
  codeChanged: "void:code:changed",
  codeShells: "void:code:shells",
  codeTermStart: "void:code:term-start",
  codeTermWrite: "void:code:term-write",
  codeTermResize: "void:code:term-resize",
  codeTermKill: "void:code:term-kill",
  codeTermData: "void:code:term-data",
  codeTermEnd: "void:code:term-end",
  zoom: "void:window:zoom",
  press: "void:window:press",
  fullScreen: "void:window:full-screen",
  quit: "void:window:quit",
  fileMkdir: "void:files:mkdir",
  fileRun: "void:files:run",
  filePick: "void:files:pick",
  folderPick: "void:files:pick-folder",
  personalModelsGet: "void:personal:models",
  personalModelsSave: "void:personal:models-save",
  personalModelsSearch: "void:personal:models-search",
  picturesGet: "void:pictures:get",
  picturesSetUp: "void:pictures:set-up",
  picturesMove: "void:pictures:move",
  picturesCancel: "void:pictures:cancel",
  modelSuite: "void:models:suite",
  modelsNewest: "void:models:newest",
  modelChoose: "void:models:choose",
  modelFetch: "void:models:fetch",
  modelCancel: "void:models:cancel",
  modelLook: "void:models:look",
  modelAdd: "void:models:add",
  modelOptimise: "void:models:optimise",
  modelStop: "void:models:stop",
  modelPick: "void:models:pick",
  modelShow: "void:models:show",
  fileVideo: "void:files:video",
  modelsWarm: "void:models:warm",
  bootModel: "void:boot-model",
  ready: "void:ready",
  approvalsList: "void:approvals:list",
  approvalDecide: "void:approvals:decide",
  approvalRevoke: "void:approvals:revoke",
  accessGrantsList: "void:access:list",
  accessAppsList: "void:access:apps",
  accessGrantsCreate: "void:access:create",
  accessGrantsRevoke: "void:access:revoke",
  accessPolicySet: "void:access:policy",
  greeting: "void:greeting",
  voiceStatus: "void:voice:status",
  voiceSpeak: "void:voice:speak",
  voiceStop: "void:voice:stop",
  voiceListenStart: "void:voice:listen-start",
  voiceListenStop: "void:voice:listen-stop",
  voiceTurn: "void:voice:turn",
  voiceCancel: "void:voice:cancel",
  voiceMute: "void:voice:mute",
  voiceLearn: "void:voice:learn",
  voiceForget: "void:voice:forget",
  voiceAddPerson: "void:voice:add-person",
  voiceRemovePerson: "void:voice:remove-person",
  updatesGet: "void:updates:get",
  updatesLook: "void:updates:look",
  updatesChoose: "void:updates:choose",
  updatesDaily: "void:updates:daily",
  updatesSeen: "void:updates:seen",
  companionGet: "void:companion:get",
  companionSet: "void:companion:set",
  noticeReveal: "void:notices:reveal",
  noticesClear: "void:notices:clear",
  overview: "void:overview",
  memoriesList: "void:memories:list",
  memoriesCreate: "void:memories:create",
  memoriesUpdate: "void:memories:update",
  memoriesDelete: "void:memories:delete",
  speechList: "void:speech:list",
  speechUpdate: "void:speech:update",
  speechDelete: "void:speech:delete",
  modelsList: "void:models:list",
  agentsList: "void:agents:list",
  agentsPropose: "void:agents:propose",
  agentsTrio: "void:agents:trio",
  agentsLifecycle: "void:agents:lifecycle",
  agentRunsCreate: "void:agent-runs:create",
  agentRunsList: "void:agent-runs:list",
  agentRunsCancel: "void:agent-runs:cancel",
  projectsList: "void:projects:list",
  projectsDemo: "void:projects:demo",
  projectsLifecycle: "void:projects:lifecycle",
  projectRunsStart: "void:project-runs:start",
  projectRunsList: "void:project-runs:list",
  projectRunsCancel: "void:project-runs:cancel",
  projectRunsApprove: "void:project-runs:approve",
  projectRunsResume: "void:project-runs:resume",
  projectSchedulesList: "void:project-schedules:list",
  projectSchedulesCreate: "void:project-schedules:create",
  projectSchedulesToggle: "void:project-schedules:toggle",
  reportFrames: "void:telemetry:frames",
  shellInfo: "void:shell:info",
  setOrb: "void:orb:set",
  orbState: "void:orb:get",
  showMain: "void:window:show-main",
  fitWindow: "void:window:fit",
  windowMaximized: "void:window:maximized",
  maximized: "void:window:maximized-state",
  connectionState: "void:connection:get",
  event: "void:event",
  connection: "void:connection",
  orb: "void:orb:state",
  watchPointer: "void:pointer:watch",
  pointer: "void:pointer",
} as const;

export const MAX_MESSAGE_CHARS = 48_000;
export const MAX_TITLE_CHARS = 120;
export const MAX_QUERY_CHARS = 200;
export const MAX_COPY_CHARS = 2_000_000;
export const RECENT_EVENTS = 300;
/** Per speak() IPC chunk. Long replies are split in the renderer before calling speak. */
export const MAX_SPEAK_CHARS = 8_000;
export const MAX_TOOL_ARGS_CHARS = 64_000;
