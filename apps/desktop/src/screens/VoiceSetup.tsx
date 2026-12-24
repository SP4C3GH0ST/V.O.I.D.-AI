import { useState } from "react";
import type { VoidState } from "../useVoid";

type Step = "idle" | "owner" | "own";

/** Teaches V.O.I.D. the owner's voice and its own, as this microphone hears them. Nothing is recorded to disk. */
export function VoiceSetup({ state }: { state: VoidState }) {
  const [step, setStep] = useState<Step>("idle");
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const voice = state.voice;
  if (!voice) return null;

  const run = async () => {
    setResult(null);
    setStep("owner");
    const first = await window.void.voiceLearn("owner");
    let failed = first.ok ? null : first.error;
    if (first.ok) {
      setStep("own");
      const second = await window.void.voiceLearn("own");
      failed = second.ok ? null : second.error;
    }
    setStep("idle");
    setResult(failed ? { ok: false, text: failed } : { ok: true, text: "Done. Now you can talk over me, and I listen only to you." });
    void state.refresh();
  };

  return (
    <div className="voice-setup" data-testid="voice-setup">
      <h3>Know my voice</h3>
      <p className="hint">
        {voice.knows_owner
          ? "V.O.I.D. knows your voice from its own. You can interrupt it by talking, and it ignores other voices."
          : "Until this is done, V.O.I.D. does not listen while it is talking, so it cannot hear itself. After it, you can interrupt by talking."}
      </p>
      {step === "owner" && (
        <blockquote role="status">
          <strong>Microphone on. Read this aloud, in your normal voice, from where you usually sit:</strong>
          <span>
            Good evening. I am going to talk for a short while, so that you learn how I sound. Most days I ask about films, the news, and
            whatever I am working on. Sometimes I change my mind in the middle of a sentence, and then I say: no, wait, that is not what I
            meant. Open the last file, tell me the time, and remind me what we decided yesterday. When I say stop, I mean stop.
          </span>
          <span className="muted">It goes on by itself when it has heard enough.</span>
        </blockquote>
      )}
      {step === "own" && (
        <blockquote role="status">
          <strong>Now stay quiet. V.O.I.D. is talking, and listening to how it sounds here.</strong>
        </blockquote>
      )}
      {result && (
        <p className={result.ok ? "hint" : "notice-inline"} role="status">
          {result.text}
        </p>
      )}
      <div className="button-row">
        {step === "idle" ? (
          <button type="button" disabled={!voice.can_learn || voice.muted} onClick={() => void run()}>
            {voice.knows_owner ? "Teach it again" : "Start voice setup (1 minute)"}
          </button>
        ) : (
          <button type="button" className="ghost" onClick={() => void window.void.voiceCancel()}>
            Stop
          </button>
        )}
        {voice.knows_owner && step === "idle" && (
          <button type="button" className="ghost" onClick={() => void window.void.voiceForget().then(() => state.refresh())}>
            Forget my voice
          </button>
        )}
      </div>
      {!voice.can_learn && <p className="hint">The voice model is missing. Run scripts\setup_voice.py once.</p>}
    </div>
  );
}
