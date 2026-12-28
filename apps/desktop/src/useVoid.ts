import { useCallback, useEffect, useMemo, useState } from "react";
import type { Capabilities, CompanionOut, Health, ReadyOut, VoiceStatusOut, VoidEvent } from "@void/contracts";
import type { ConnectionState } from "../electron/bridge";
import {
  applyEvents,
  deriveView,
  EMPTY_MODEL,
  seedApprovals,
  seedRuns,
  seedVoice,
  type CoreModel,
  type CoreView,
} from "./core/state";

const POLL_MS = 5000;
const READY_MS = 400;
const CLOCK_MS = 1000;

export interface VoidState {
  health: Health | null;
  caps: Capabilities | null;
  voice: VoiceStatusOut | null;
  companion: CompanionOut | null;
  ready: ReadyOut | null;
  apiError: string | null;
  connection: ConnectionState;
  core: CoreView;
  refresh: () => Promise<void>;
  /** Live events as they arrive, for screens that keep their own views (chat, activity). */
  subscribe: (fn: (e: VoidEvent) => void) => () => void;
}

type Listener = (e: VoidEvent) => void;

/** Status shared by the main window and the ambient orb. Everything comes from the API; nothing is simulated. */
export function useVoid(): VoidState {
  const [health, setHealth] = useState<Health | null>(null);
  const [caps, setCaps] = useState<Capabilities | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [voice, setVoice] = useState<VoiceStatusOut | null>(null);
  const [companion, setCompanion] = useState<CompanionOut | null>(null);
  const [ready, setReady] = useState<ReadyOut | null>(null);
  const [connection, setConnection] = useState<ConnectionState>("connecting");
  const [model, setModel] = useState<CoreModel>(EMPTY_MODEL);
  const [now, setNow] = useState(() => Date.now());
  const [listeners] = useState(() => new Set<Listener>());

  const refresh = useCallback(async () => {
    const [h, c, v, p, r] = await Promise.all([
      window.void.health(),
      window.void.capabilities(),
      window.void.voiceStatus(),
      window.void.companion(),
      window.void.ready(),
    ]);
    if (h.ok) setHealth(h.value);
    if (c.ok) setCaps(c.value);
    if (v.ok) setVoice(v.value);
    if (p.ok) setCompanion(p.value);
    if (r.ok) setReady(r.value);
    setApiError(h.ok ? null : h.error);
  }, []);

  useEffect(() => {
    void refresh();
    const timer = setInterval(() => void refresh(), POLL_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  // Poll faster while models are still loading so the banner lists every model that is actually warming.
  useEffect(() => {
    const idle = Boolean(ready?.ready) && (ready?.warming?.length ?? 0) === 0;
    const timer = setInterval(() => {
      void window.void.ready().then((r) => {
        if (r.ok) setReady(r.value);
      });
    }, idle ? 1000 : READY_MS);
    return () => clearInterval(timer);
  }, [ready?.ready, ready?.warming?.length]);

  useEffect(() => {
    const clock = setInterval(() => setNow(Date.now()), CLOCK_MS);
    return () => clearInterval(clock);
  }, []);

  useEffect(() => {
    const offEvent = window.void.onEvent((frame) => {
      if (frame.type !== "event") return;
      setModel((m) => applyEvents(m, [frame.event]));
      setNow(Date.now());
      for (const fn of listeners) fn(frame.event);
      if (frame.event.type === "notice.arrived" || frame.event.type === "system.power") {
        void window.void.companion().then((r) => {
          if (r.ok) setCompanion(r.value);
        });
      }
    });
    let pushed = false;
    const onState = (state: ConnectionState) => {
      setConnection(state);
      // After any (re)connect, the run list is the source of truth for what is still active.
      if (state === "connected") {
        void window.void.activeRuns().then((r) => {
          if (r.ok) setModel((m) => seedRuns(m, r.value));
        });
        void window.void.listApprovals().then((r) => {
          if (r.ok) setModel((m) => seedApprovals(m, r.value));
        });
        void window.void.voiceStatus().then((r) => {
          if (!r.ok) return;
          setVoice(r.value);
          const current = r.value.muted ? "muted" : r.value.listening ? "listening" : r.value.speaking ? "speaking" : "idle";
          setModel((m) => seedVoice(m, current));
        });
      }
    };
    const offConn = window.void.onConnection((state) => {
      pushed = true;
      onState(state);
    });
    // A window opened after the stream connected (the orb) has missed the push; ask for the current state.
    void window.void.connectionState().then((r) => {
      if (r.ok && !pushed) onState(r.value);
    });
    return () => {
      offEvent();
      offConn();
    };
  }, [listeners]);

  const subscribe = useCallback(
    (fn: Listener) => {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
    [listeners],
  );

  const core = useMemo(
    () => deriveView(model, { connection, apiReachable: apiError === null && health !== null, health }, now),
    [model, connection, apiError, health, now],
  );

  return { health, caps, voice, companion, ready, apiError, connection, core, refresh, subscribe };
}
