import { useCallback, useEffect, useRef, useState } from "react";
import type { VoidEvent } from "@void/contracts";
import { MAX_SPEAK_CHARS } from "../../electron/bridge";

export type TalkPhase = "off" | "listening" | "working" | "speaking";

const GOODBYE = /^(stop listening|goodbye|bye|that's all|end (the )?conversation)[.!]?$/i;

/** What one event means for a voice conversation waiting on `conversationId`. */
export function replyOutcome(e: VoidEvent, conversationId: string): { say: string } | "ended" | null {
  if (e.conversation_id !== conversationId) return null;
  const p = e.payload as Record<string, unknown>;
  if (e.type === "model.stream.completed") return { say: String(p.text ?? "") };
  if (e.type === "run.state.changed" && (p.status === "failed" || p.status === "cancelled")) return "ended";
  return null;
}

/**
 * Hands-free conversation: listen until the owner pauses, send it, speak the reply, listen again.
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

  const speak = useCallback(
    async (text: string, listen: () => Promise<void>) => {
      const mine = session.current;
      waitingFor.current = null;
      setPhase("speaking");
      const r = await window.void.speak(text.trim().slice(0, MAX_SPEAK_CHARS) || "Done.");
      if (session.current !== mine) return;
      if (!r.ok) {
        latest.current.notify(r.error);
        void listen();
      }
    },
    [setPhase],
  );

  const listen = useCallback(async (): Promise<void> => {
    const mine = session.current;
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
    setPhase("working");
    const id = await latest.current.send(text);
    if (session.current !== mine) return;
    if (!id) return end();
    waitingFor.current = id;
    // A very quick reply can finish before the send call returns.
    for (const e of early.current) {
      const outcome = replyOutcome(e, id);
      if (outcome === "ended") return end();
      if (outcome) return speak(outcome.say, listen);
    }
  }, [end, setPhase, speak]);

  useEffect(
    () =>
      subscribe((e) => {
        if (phaseRef.current === "working") {
          if (!waitingFor.current) {
            early.current.push(e);
            return;
          }
          const outcome = replyOutcome(e, waitingFor.current);
          if (outcome === "ended") end();
          else if (outcome) void speak(outcome.say, listen);
        } else if (e.type === "voice.state_changed") {
          const voice = (e.payload as Record<string, unknown>).state;
          if (voice === "muted") end();
          else if (voice === "idle" && phaseRef.current === "speaking") void listen();
        }
      }),
    [subscribe, end, listen, speak],
  );

  const start = useCallback(() => {
    if (phaseRef.current !== "off") return;
    session.current++;
    void listen();
  }, [listen]);

  /** Cut the spoken reply short; listening resumes when the API reports that speech has stopped. */
  const interrupt = useCallback(() => void window.void.stopSpeaking(), []);

  return { phase, start, end, interrupt };
}
