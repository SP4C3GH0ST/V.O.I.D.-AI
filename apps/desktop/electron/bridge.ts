import type {
  Capabilities,
  Conversation,
  EventFrame,
  Health,
  Run,
  SubmitOut,
  VoidEvent,
} from "@void/contracts";

export type ConnectionState = "connecting" | "connected" | "reconnecting";

/** Failures crossing the bridge carry a safe message only; never a token or a stack trace. */
export type BridgeResult<T> = { ok: true; value: T } | { ok: false; error: string; status?: number };

/** The only surface the sandboxed renderer can reach, exposed as `window.void`. */
export interface VoidBridge {
  health(): Promise<BridgeResult<Health>>;
  capabilities(): Promise<BridgeResult<Capabilities>>;
  listConversations(): Promise<BridgeResult<Conversation[]>>;
  createConversation(): Promise<BridgeResult<Conversation>>;
  listEvents(conversationId: string): Promise<BridgeResult<VoidEvent[]>>;
  sendMessage(conversationId: string, text: string): Promise<BridgeResult<SubmitOut>>;
  cancelRun(runId: string): Promise<BridgeResult<Run>>;
  onEvent(listener: (frame: EventFrame) => void): () => void;
  onConnection(listener: (state: ConnectionState) => void): () => void;
}

export const CHANNELS = {
  health: "void:health",
  capabilities: "void:capabilities",
  listConversations: "void:conversations:list",
  createConversation: "void:conversations:create",
  listEvents: "void:events:list",
  sendMessage: "void:messages:send",
  cancelRun: "void:runs:cancel",
  event: "void:event",
  connection: "void:connection",
} as const;

export const MAX_MESSAGE_CHARS = 16_000;
