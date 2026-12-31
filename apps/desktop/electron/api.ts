import WebSocket from "ws";
import type { EventFrame } from "@void/contracts";
import type { BridgeResult, ConnectionState } from "./bridge";

const REQUEST_TIMEOUT_MS = 15_000;
/** A hands-free turn holds its request while the owner speaks (60 s at most) and is transcribed. */
export const VOICE_TURN_TIMEOUT_MS = 120_000;
/** A voice-test read is never cut short; the API gives up after four minutes. */
export const VOICE_SETUP_TIMEOUT_MS = 300_000;
/** A local model can take a while over a long file. */
export const CODE_EDIT_TIMEOUT_MS = 240_000;
const MAX_BACKOFF_MS = 10_000;

/** HTTP client for the local API. Lives only in the main process, which is the only holder of the token. */
export class ApiClient {
  constructor(
    private readonly base: URL,
    private readonly token: string,
  ) {}

  async request<T>(method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE", path: string, body?: unknown, timeoutMs = REQUEST_TIMEOUT_MS): Promise<BridgeResult<T>> {
    let response: Response;
    try {
      response = await fetch(new URL(path, this.base), {
        method,
        headers: {
          Authorization: `Bearer ${this.token}`,
          ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch {
      return { ok: false, error: "VOID API is not reachable" };
    }
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      return { ok: false, status: response.status, error: errorText(payload, response.status) };
    }
    return { ok: true, value: payload as T };
  }
}

function errorText(payload: unknown, status: number): string {
  const detail = (payload as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail.slice(0, 300);
  if (Array.isArray(detail)) return "request was rejected as invalid";
  return `request failed (HTTP ${status})`;
}

/**
 * Keeps one WebSocket to `/v1/events`, reconnecting with `since=<last seq>` so nothing is missed or repeated.
 */
export class EventStream {
  private socket: WebSocket | null = null;
  private lastSeq = 0;
  private attempt = 0;
  private stopped = false;
  private timer: NodeJS.Timeout | null = null;

  constructor(
    private readonly base: URL,
    private readonly token: string,
    private readonly onFrame: (frame: EventFrame) => void,
    private readonly onState: (state: ConnectionState) => void,
  ) {}

  start(since = 0): void {
    this.lastSeq = since;
    this.connect("connecting");
  }

  stop(): void {
    this.stopped = true;
    if (this.timer) clearTimeout(this.timer);
    this.socket?.close();
  }

  private connect(state: ConnectionState): void {
    if (this.stopped) return;
    this.onState(state);
    const url = new URL(`/v1/events?since=${this.lastSeq}`, this.base);
    url.protocol = "ws:";
    const socket = new WebSocket(url, { headers: { Authorization: `Bearer ${this.token}` }, maxPayload: 1 << 20 });
    this.socket = socket;
    socket.on("open", () => {
      this.attempt = 0;
      this.onState("connected");
    });
    socket.on("message", (data) => {
      let frame: EventFrame;
      try {
        frame = JSON.parse(data.toString()) as EventFrame;
      } catch {
        return;
      }
      if (frame.type === "event") {
        if (frame.event.seq <= this.lastSeq) return;
        this.lastSeq = frame.event.seq;
      }
      this.onFrame(frame);
    });
    socket.on("error", () => undefined);
    socket.on("close", () => {
      if (this.stopped) return;
      const delay = Math.min(MAX_BACKOFF_MS, 500 * 2 ** this.attempt++);
      this.timer = setTimeout(() => this.connect("reconnecting"), delay);
    });
  }
}
