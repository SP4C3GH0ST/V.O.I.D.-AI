import { useCallback, useEffect, useRef, useState } from "react";
import type { VoidEvent } from "@void/contracts";

export type TalkPhase = "off" | "listening" | "working" | "speaking";

const GOODBYE = /^(stop listening|goodbye|bye|that's all|end (the )?conversation)[.!]?$/i;

/** What one event means for a voice conversation waiting on `conversationId`. */
export function replyOutcome(e: VoidEvent, conversationId: string): "completed" | "ended" | null {
  if (e.conversation_id !== conversationId) return null;
  const p = e.payload as Record<string, unknown>;
  if (e.type === "model.stream.completed") return "completed";
  if (e.type === "run.state.changed" && (p.status === "failed" || p.status === "cancelled")) return "ended";
  return null;
}

/**
 * Hands-free conversation: listen until the owner pauses, send it, hear the reply, listen again. The API speaks
 * the reply while it is being written; this follows along and says when to listen.
 * It starts only when the owner presses the button, and stops by itself after a silence.
 */
export function useTalk(
  subscribe: (fn: (e: VoidEvent) => void) => () => void,
  send: (text: string) => Promise<string | null>,
  notify: (text: string) => void,
) {
  const [phase, setPhaseState] = useState<TalkPhase>("off");
  const phaseRef = useRef<TalkPhase>("off");
  const waitingFor = useRef<string | null>(null);
  const early = useRef<VoidEvent[]>([]);
  const completed = useRef(false);
  // Each start or end begins a new session, so answers to an older one are ignored.
  const session = useRef(0);
  const latest = useRef({ send, notify });
  latest.current = { send, notify };

  const setPhase = useCallback((p: TalkPhase) => {
    phaseRef.current = p;
    setPhaseState(p);
  }, []);

  const end = useCallback(
    (why?: string) => {
      if (phaseRef.current === "off") return;
      session.current++;
      waitingFor.current = null;
      setPhase("off");
      if (why) latest.current.notify(why);
      void window.void.voiceCancel();
    },
    [setPhase],
  );

  const listen = useCallback(async (): Promise<void> => {
    const mine = session.current;
    waitingFor.current = null;
    setPhase("listening");
    const r = await window.void.voiceTurn();
    if (session.current !== mine) return;
    if (!r.ok) return end(r.error);
    if (r.value.ended === "cancelled") return end();
    if (r.value.ended === "silence") return end("Voice conversation ended: nothing was said for 20 seconds.");
    const text = r.value.text.trim();
    if (!text) return listen();
    if (GOODBYE.test(text)) return end();
    early.current = [];
    completed.current = false;
    setPhase("working");
    const id = await latest.current.send(text);
    if (session.current !== mine) return;
    if (!id) return end();
    waitingFor.current = id;
    // A very quick reply can begin, or finish, before the send call returns.
    for (const e of early.current) follow.current(e);
  }, [end, setPhase]);

  const follow = useRef<(e: VoidEvent) => void>(() => undefined);
  follow.current = (e) => {
    if (!waitingFor.current) return;
    const outcome = replyOutcome(e, waitingFor.current);
    if (outcome === "ended") return end();
    if (outcome === "completed") completed.current = true;
    if (e.type !== "voice.state_changed") return;
    const voice = (e.payload as Record<string, unknown>).state;
    if (voice === "speaking") setPhase("speaking");
    // Speech ends after the reply is complete, even when there was nothing to say.
    else if (voice === "idle" && completed.current) void listen();
  };

  useEffect(
    () =>
      subscribe((e) => {
        if (phaseRef.current === "off") return;
        if (e.type === "voice.state_changed" && (e.payload as Record<string, unknown>).state === "muted") return end();
        if (phaseRef.current === "working" && !waitingFor.current) early.current.push(e);
        else follow.current(e);
      }),
    [subscribe, end],
  );

  const start = useCallback(() => {
    if (phaseRef.current !== "off") return;
    session.current++;
    void listen();
  }, [listen]);

  /** Cut the reply short, also when it is still being written, and listen. */
  const interrupt = useCallback(() => {
    const mine = session.current;
    waitingFor.current = null;
    void window.void.stopSpeaking().then(() => {
      if (session.current === mine) void listen();
    });
  }, [listen]);

  return { phase, start, end, interrupt };
}
