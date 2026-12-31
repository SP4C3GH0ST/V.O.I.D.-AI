import { useCallback, useEffect, useRef, useState } from "react";
import type { VoidEvent } from "@void/contracts";

export type TalkPhase = "off" | "listening" | "working" | "speaking";

const GOODBYE =
  /^((ok|okay|alright|thanks|thank you|right)[,.!]? )*(stop listening|good ?bye|bye|end (the )?(conversation|link|call)|hang up)(,? (void|sir))?[.!]?$/i;
/** Said to cut a reply short or to have quiet; there is nothing to answer, and the microphone stays open. */
const HUSH = /^((ok|okay|please|now|just|stop( talking| it)?|wait|enough|quiet|be quiet|silence|pause|shush|hush|shut up|void)[,.!]*\s*)+$/i;
/** Accidental fragments while talking over a reply — keep listening, do not start a new chat turn. */
const FILLER =
  /^(one more|two more|thank you|thanks|okay|ok)([,.\s]+(one more|two more|thank you|thanks|okay|ok))*[.!]*$/i;

/** How V.O.I.D.'s last reply ended: with a step of something being set up, with a question, or with neither. */
export type Asked = "setup" | "question" | null;

/**
 * What to do with something heard. After a question "okay" is an answer, so it is sent; while a task is being set up
 * even "stop" is one. "That will be all" is sent as well: V.O.I.D. says a short word and then keeps quiet, listening.
 */
export function heardAs(text: string, asked: Asked): "send" | "ignore" | "end" {
  if (GOODBYE.test(text)) return "end";
  if (asked === "setup") return "send";
  if (asked === "question") return HUSH.test(text) && !/^\W*(ok|okay|please|now|just|void|\W)+$/i.test(text) ? "ignore" : "send";
  return HUSH.test(text) || FILLER.test(text) ? "ignore" : "send";
}
/** Each silent turn lasts 20 seconds. */
const MAX_SILENT_TURNS = 9;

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
 * the reply while it is being written, and stops when the owner talks over it; this follows along and says when
 * the next turn starts. It opens with a short greeting, starts only when the owner presses the button, and stops by
 * itself after a long silence.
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
  const silent = useRef(0);
  const asked = useRef<Asked>(null);
  const [greeting, setGreeting] = useState<string | null>(null);
  const greeted = useRef<(() => void) | null>(null);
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
      greeted.current?.();
      asked.current = null;
      setGreeting(null);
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
    const r = await window.void.voiceTurn(true);
    if (session.current !== mine) return;
    if (!r.ok) return end(r.error);
    if (r.value.ended === "cancelled") return end();
    if (r.value.ended === "silence") {
      if (++silent.current >= MAX_SILENT_TURNS) return end("Voice conversation ended: nothing was said for three minutes.");
      return listen();
    }
    silent.current = 0;
    const text = r.value.text.trim();
    const meant = text ? heardAs(text, asked.current) : "ignore";
    if (meant === "ignore") return listen();
    if (meant === "end") return end();
    asked.current = null;
    setGreeting(null);
    early.current = [];
    completed.current = false;
    setPhase("working");
    // Drop any leftover TTS from a prior turn so a new ask never continues the old story aloud.
    await window.void.stopSpeaking();
    if (session.current !== mine) return;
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
    // Interrupted cancel ends the run — stay in conversation and listen; do not hang up.
    // Interrupt + cancelled both fire: only one listen, never stack a second turn.
    if (outcome === "ended") {
      waitingFor.current = null;
      completed.current = false;
      if (phaseRef.current === "speaking" || phaseRef.current === "working") void listen();
      return;
    }
    if (outcome === "completed") {
      completed.current = true;
      const { dialogue, text } = e.payload as Record<string, unknown>;
      asked.current = dialogue ? "setup" : /\?\W*$/.test(String(text ?? "")) ? "question" : null;
    }
    if (e.type !== "voice.state_changed") return;
    const { state: voice, interrupted } = e.payload as Record<string, unknown>;
    if (interrupted === true) {
      waitingFor.current = null;
      completed.current = false;
      if (phaseRef.current !== "listening") void listen();
      return;
    }
    if (voice === "speaking") setPhase("speaking");
    // Speech ends after the reply is complete, even when there was nothing to say.
    else if (voice === "idle" && completed.current) void listen();
  };

  useEffect(
    () =>
      subscribe((e) => {
        if (phaseRef.current === "off") return;
        if (e.type === "voice.state_changed" && (e.payload as Record<string, unknown>).state === "muted") return end();
        if (greeted.current) {
          if (e.type === "voice.state_changed" && (e.payload as Record<string, unknown>).state === "idle") greeted.current();
        } else if (phaseRef.current === "working" && !waitingFor.current) early.current.push(e);
        else follow.current(e);
      }),
    [subscribe, end],
  );

  const start = useCallback(() => {
    if (phaseRef.current !== "off") return;
    const mine = ++session.current;
    silent.current = 0;
    asked.current = null;
    setPhase("speaking");
    void (async () => {
      const hello = await window.void.greeting();
      if (session.current !== mine) return;
      if (hello.ok) {
        const words = [hello.value.hello, hello.value.news ?? hello.value.line].join(" ");
        setGreeting(words);
        // The state can already be idle again when the call returns, so waiting begins before it.
        const said = new Promise<void>((resolve) => {
          const done = () => {
            greeted.current = null;
            clearTimeout(limit);
            resolve();
          };
          const limit = setTimeout(done, 3000 + words.length * 110);
          greeted.current = done;
        });
        const spoken = await window.void.speak(words);
        if (!spoken.ok) greeted.current?.();
        await said;
      }
      if (session.current === mine) void listen();
    })();
  }, [listen, setPhase]);

  /** Cut the reply short, also when it is still being written, and listen. */
  const interrupt = useCallback(() => {
    if (greeted.current) {
      // The greeting is waited for; its end starts the listening.
      void window.void.stopSpeaking().then(() => greeted.current?.());
      return;
    }
    const mine = session.current;
    waitingFor.current = null;
    void window.void.stopSpeaking().then(() => {
      if (session.current === mine) void listen();
    });
  }, [listen]);

  return { phase, start, end, interrupt, greeting };
}
