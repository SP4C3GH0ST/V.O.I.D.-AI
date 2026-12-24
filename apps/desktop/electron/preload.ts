import { contextBridge, ipcRenderer, type IpcRendererEvent } from "electron";
import type { EventFrame } from "@void/contracts";
import { CHANNELS, type ConnectionState, type PointerPosition, type VoidBridge } from "./bridge";

function subscribe<T>(channel: string, listener: (value: T) => void): () => void {
  const handler = (_e: IpcRendererEvent, value: T) => listener(value);
  ipcRenderer.on(channel, handler);
  return () => ipcRenderer.removeListener(channel, handler);
}

const bridge: VoidBridge = {
  health: () => ipcRenderer.invoke(CHANNELS.health),
  capabilities: () => ipcRenderer.invoke(CHANNELS.capabilities),
  listConversations: (query) => ipcRenderer.invoke(CHANNELS.listConversations, query),
  createConversation: () => ipcRenderer.invoke(CHANNELS.createConversation),
  updateConversation: (conversationId, patch) => ipcRenderer.invoke(CHANNELS.updateConversation, conversationId, patch),
  deleteConversation: (conversationId) => ipcRenderer.invoke(CHANNELS.deleteConversation, conversationId),
  history: (conversationId) => ipcRenderer.invoke(CHANNELS.history, conversationId),
  recentEvents: () => ipcRenderer.invoke(CHANNELS.recentEvents),
  sendMessage: (conversationId, text, options) =>
    ipcRenderer.invoke(CHANNELS.sendMessage, conversationId, text, options),
  copyText: (text) => ipcRenderer.invoke(CHANNELS.copyText, text),
  cancelRun: (runId) => ipcRenderer.invoke(CHANNELS.cancelRun, runId),
  activeRuns: () => ipcRenderer.invoke(CHANNELS.activeRuns),
  stopAll: () => ipcRenderer.invoke(CHANNELS.stopAll),
  audit: () => ipcRenderer.invoke(CHANNELS.audit),
  listTools: () => ipcRenderer.invoke(CHANNELS.listTools),
  previewTool: (request) => ipcRenderer.invoke(CHANNELS.toolPreview, request),
  executeTool: (request) => ipcRenderer.invoke(CHANNELS.toolExecute, request),
  openFile: (path) => ipcRenderer.invoke(CHANNELS.fileOpen, path),
  workspaceImage: (path) => ipcRenderer.invoke(CHANNELS.fileImage, path),
  listApprovals: () => ipcRenderer.invoke(CHANNELS.approvalsList),
  decideApproval: (approvalId, approve) => ipcRenderer.invoke(CHANNELS.approvalDecide, approvalId, approve),
  revokeApproval: (approvalId) => ipcRenderer.invoke(CHANNELS.approvalRevoke, approvalId),
  voiceStatus: () => ipcRenderer.invoke(CHANNELS.voiceStatus),
  speak: (text) => ipcRenderer.invoke(CHANNELS.voiceSpeak, text),
  stopSpeaking: () => ipcRenderer.invoke(CHANNELS.voiceStop),
  listenStart: () => ipcRenderer.invoke(CHANNELS.voiceListenStart),
  listenStop: () => ipcRenderer.invoke(CHANNELS.voiceListenStop),
  voiceTurn: (conversation) => ipcRenderer.invoke(CHANNELS.voiceTurn, conversation),
  voiceCancel: () => ipcRenderer.invoke(CHANNELS.voiceCancel),
  setMuted: (muted) => ipcRenderer.invoke(CHANNELS.voiceMute, muted),
  listMemories: (query, scope) => ipcRenderer.invoke(CHANNELS.memoriesList, query, scope),
  createMemory: (input) => ipcRenderer.invoke(CHANNELS.memoriesCreate, input),
  updateMemory: (memoryId, patch) => ipcRenderer.invoke(CHANNELS.memoriesUpdate, memoryId, patch),
  deleteMemory: (memoryId) => ipcRenderer.invoke(CHANNELS.memoriesDelete, memoryId),
  listModels: () => ipcRenderer.invoke(CHANNELS.modelsList),
  listAgents: () => ipcRenderer.invoke(CHANNELS.agentsList),
  proposeAgent: (input) => ipcRenderer.invoke(CHANNELS.agentsPropose, input),
  proposeTrio: (topic) => ipcRenderer.invoke(CHANNELS.agentsTrio, topic),
  agentLifecycle: (agentId, action) => ipcRenderer.invoke(CHANNELS.agentsLifecycle, agentId, action),
  createAgentRun: (agentId, input) => ipcRenderer.invoke(CHANNELS.agentRunsCreate, agentId, input),
  listAgentRuns: (definitionId) => ipcRenderer.invoke(CHANNELS.agentRunsList, definitionId),
  cancelAgentRun: (runId) => ipcRenderer.invoke(CHANNELS.agentRunsCancel, runId),
  listProjects: () => ipcRenderer.invoke(CHANNELS.projectsList),
  createDemoProject: (topic) => ipcRenderer.invoke(CHANNELS.projectsDemo, topic),
  projectLifecycle: (projectId, action) => ipcRenderer.invoke(CHANNELS.projectsLifecycle, projectId, action),
  startProjectRun: (projectId) => ipcRenderer.invoke(CHANNELS.projectRunsStart, projectId),
  listProjectRuns: (projectId) => ipcRenderer.invoke(CHANNELS.projectRunsList, projectId),
  cancelProjectRun: (runId) => ipcRenderer.invoke(CHANNELS.projectRunsCancel, runId),
  approveProjectNode: (runId, nodeId, approve) => ipcRenderer.invoke(CHANNELS.projectRunsApprove, runId, nodeId, approve),
  resumeProjectRun: (runId) => ipcRenderer.invoke(CHANNELS.projectRunsResume, runId),
  listProjectSchedules: (projectId) => ipcRenderer.invoke(CHANNELS.projectSchedulesList, projectId),
  createProjectSchedule: (projectId, input) => ipcRenderer.invoke(CHANNELS.projectSchedulesCreate, projectId, input),
  toggleProjectSchedule: (scheduleId, enabled) => ipcRenderer.invoke(CHANNELS.projectSchedulesToggle, scheduleId, enabled),
  reportFrames: (report) => ipcRenderer.invoke(CHANNELS.reportFrames, report),
  shellInfo: () => ipcRenderer.invoke(CHANNELS.shellInfo),
  setOrb: (enabled) => ipcRenderer.invoke(CHANNELS.setOrb, enabled),
  showMain: () => ipcRenderer.invoke(CHANNELS.showMain),
  connectionState: () => ipcRenderer.invoke(CHANNELS.connectionState),
  onEvent: (listener) => subscribe<EventFrame>(CHANNELS.event, listener),
  onConnection: (listener) => subscribe<ConnectionState>(CHANNELS.connection, listener),
  onOrb: (listener) => subscribe<boolean>(CHANNELS.orb, listener),
  watchPointer: (on) => ipcRenderer.invoke(CHANNELS.watchPointer, on),
  onPointer: (listener) => subscribe<PointerPosition>(CHANNELS.pointer, listener),
};

contextBridge.exposeInMainWorld("void", bridge);
