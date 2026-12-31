import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Capabilities, CompanionOut, Health, ReadyOut, VoiceStatusOut, VoidEvent } from "@void/contracts";
import type { ConnectionState } from "../electron/bridge";
import { models, usable } from "./models";
import {
  applyEvents,
  deriveView,
  EMPTY_MODEL,
  ERROR_HOLD_MS,
  seedApprovals,
  seedRuns,
  seedVoice,
  STOPPED_HOLD_MS,
  type CoreModel,
  type CoreView,
} from "./core/state";

const POLL_MS = 5000;
/** Models and permissions change rarely; whether the parts are healthy has to show within seconds. */
const CAPS_EVERY = 6;
const READY_MS = 700;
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

  const load = useCallback(async (everything: boolean) => {
    const [h, c, v, p, r] = await Promise.all([
      window.void.health(),
      everything ? window.void.capabilities() : null,
      window.void.voiceStatus(),
      window.void.companion(),
      window.void.ready(),
    ]);
    if (h.ok) setHealth(keep(h.value));
    if (c?.ok) setCaps(keep(c.value));
    if (v.ok) setVoice(keep(v.value));
    if (p.ok) setCompanion(keep(p.value));
    if (r.ok) setReady(keep(r.value));
    setApiError(h.ok ? null : h.error);
  }, []);
  const refresh = useCallback(() => load(true), [load]);
  useEffect(() => models.set(usable(caps)), [caps]);

  useEffect(() => {
    let turn = 0;
    let asking = true;
    void load(true).finally(() => (asking = false));
    const timer = setInterval(() => {
      // A slow answer is waited for: asking again meanwhile would only make it slower.
      if (asking) return;
      asking = true;
      turn += 1;
      void load(turn % CAPS_EVERY === 0).finally(() => (asking = false));
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  // Faster while models are still loading, so the banner lists every model that is actually warming.
  const warming = !ready?.ready || (ready.warming?.length ?? 0) > 0 || (ready.coming != null && !ready.coming.ready);
  useEffect(() => {
    if (!warming) return;
    let asking = false;
    const timer = setInterval(() => {
      if (asking) return;
      asking = true;
      void window.void.ready().then((r) => {
        asking = false;
        if (r.ok) setReady(keep(r.value));
      });
    }, READY_MS);
    return () => clearInterval(timer);
  }, [warming]);

  const held =
    (model.stoppedAt !== null && now - model.stoppedAt < STOPPED_HOLD_MS) ||
    (model.errorAt !== null && now - model.errorAt < ERROR_HOLD_MS);
  useEffect(() => {
    if (!held) return;
    const clock = setInterval(() => setNow(Date.now()), CLOCK_MS);
    return () => clearInterval(clock);
  }, [held]);

  useEffect(() => {
    const offEvent = window.void.onEvent((frame) => {
      if (frame.type !== "event") return;
      setModel((m) => applyEvents(m, [frame.event]));
      if (frame.event.type !== "model.stream.delta" && frame.event.type !== "voice.mouth") setNow(Date.now());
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

  const view = useMemo(
    () => deriveView(model, { connection, apiReachable: apiError === null && health !== null, health }, now),
    [model, connection, apiError, health, now],
  );
  // The same words again are the same object, so that nothing is drawn again for them.
  const shown = useRef(view);
  if (JSON.stringify(shown.current) !== JSON.stringify(view)) shown.current = view;
  const core = shown.current;

  return useMemo(
    () => ({ health, caps, voice, companion, ready, apiError, connection, core, refresh, subscribe }),
    [health, caps, voice, companion, ready, apiError, connection, core, refresh, subscribe],
  );
}

/** A state update that keeps the old object when the answer says the same as before. */
function keep<T>(next: T): (current: T | null) => T {
  return (current) => (current !== null && JSON.stringify(current) === JSON.stringify(next) ? current : next);
}
