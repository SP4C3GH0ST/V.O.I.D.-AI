import { useCallback, useEffect, useRef, useState } from "react";
import { CoreStage } from "./core/CoreStage";
import { TalkPanel } from "./conversation/TalkPanel";
import { useTalk } from "./conversation/useTalk";
import { useAppearance } from "./settings";
import { useVoid } from "./useVoid";

/** Ambient orb: full VOID Persona animation + Initiate link, floating on the desktop. */
export function Orb() {
  const state = useVoid();
  const [appearance] = useAppearance();
  const [notice, setNotice] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const [reply, setReply] = useState("");
  // One chat for this orb window, so spoken turns stay in the same history.
  const chat = useRef<string | null>(null);
  const model = useRef("auto");
  model.current = state.caps?.default_model ?? "auto";

  useEffect(() => {
    document.documentElement.dataset.palette = appearance.palette;
    document.documentElement.style.setProperty("--intensity", String(appearance.intensity));
  }, [appearance.palette, appearance.intensity]);

  const sendSpoken = useCallback(async (text: string): Promise<string | null> => {
    setSaid(text);
    setReply("");
    setNotice(null);
    let id = chat.current;
    if (!id) {
      const created = await window.void.createConversation();
      if (!created.ok) {
        setNotice(created.error);
        return null;
      }
      id = created.value.id;
      chat.current = id;
    }
    const r = await window.void.sendMessage(id, text, {
      model: model.current,
      reasoning: false,
      spoken: true,
      deep: false,
    });
    if (!r.ok) {
      setNotice(r.error);
      return null;
    }
    return id;
  }, []);

  const talk = useTalk(state.subscribe, sendSpoken, setNotice);

  useEffect(() => {
    if (talk.phase === "off") return;
    return state.subscribe((e) => {
      if (e.conversation_id !== chat.current) return;
      if (e.type === "model.stream.delta") {
        const delta = (e.payload as Record<string, unknown>).delta;
        if (typeof delta === "string" && delta) setReply((t) => t + delta);
      }
    });
  }, [talk.phase, state.subscribe]);

  const talkBlocked = !state.voice?.asr_available
    ? "Speech recognition is not available."
    : state.voice.muted
      ? "Voice is muted."
      : state.core.runs.length > 0 || state.voice.listening
        ? "One moment: something is still running."
        : null;

  const orbAppearance = { ...appearance, enable3d: true };

  return (
    <div className="orb-shell" data-status={state.core.status} data-talk={talk.phase}>
      <CoreStage state={state} appearance={orbAppearance} orb />
      <div className="orb-talk">
        <TalkPanel
          phase={talk.phase}
          blocked={talkBlocked}
          duplex
          said={said}
          reply={reply}
          greeting={talk.greeting}
          onStart={() => talk.start()}
          onInterrupt={talk.interrupt}
          onEnd={() => talk.end()}
        />
        {notice && <p className="orb-notice muted">{notice}</p>}
      </div>
      <div className="orb-controls">
        <button type="button" className="orb-btn" onClick={() => void window.void.showMain()} title="Open V.O.I.D.">
          Open
        </button>
        <button type="button" className="orb-btn" onClick={() => void window.void.setOrb(false)} title="Hide the ambient orb">
          Hide
        </button>
      </div>
    </div>
  );
}
