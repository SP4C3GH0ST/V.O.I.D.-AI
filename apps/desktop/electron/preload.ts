import { contextBridge, ipcRenderer, type IpcRendererEvent } from "electron";
import type { EventFrame } from "@void/contracts";
import { CHANNELS, type ConnectionState, type VoidBridge } from "./bridge";

function subscribe<T>(channel: string, listener: (value: T) => void): () => void {
  const handler = (_e: IpcRendererEvent, value: T) => listener(value);
  ipcRenderer.on(channel, handler);
  return () => ipcRenderer.removeListener(channel, handler);
}

const bridge: VoidBridge = {
  health: () => ipcRenderer.invoke(CHANNELS.health),
  capabilities: () => ipcRenderer.invoke(CHANNELS.capabilities),
  listConversations: () => ipcRenderer.invoke(CHANNELS.listConversations),
  createConversation: () => ipcRenderer.invoke(CHANNELS.createConversation),
  listEvents: (conversationId) => ipcRenderer.invoke(CHANNELS.listEvents, conversationId),
  sendMessage: (conversationId, text) => ipcRenderer.invoke(CHANNELS.sendMessage, conversationId, text),
  cancelRun: (runId) => ipcRenderer.invoke(CHANNELS.cancelRun, runId),
  onEvent: (listener) => subscribe<EventFrame>(CHANNELS.event, listener),
  onConnection: (listener) => subscribe<ConnectionState>(CHANNELS.connection, listener),
};

contextBridge.exposeInMainWorld("void", bridge);
