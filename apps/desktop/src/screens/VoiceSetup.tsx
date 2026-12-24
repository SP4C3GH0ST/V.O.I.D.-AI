import { useState } from "react";
import type { VoidState } from "../useVoid";

type Step = "idle" | "owner" | "own" | "person";

const READ_ALOUD = (
  <>
    Good evening. I am going to talk for a short while, so that you learn how I sound. Most days I ask about films, the
    news, and whatever I am working on. Sometimes I change my mind in the middle of a sentence, and then I say: no,
    wait, that is not what I meant. Open the last file, tell me the time, and remind me what we decided yesterday. When
    I say stop, I mean stop.
  </>
);

/** Teaches V.O.I.D. allowed voices. Nothing is recorded to disk. */
export function VoiceSetup({ state }: { state: VoidState }) {
  const [step, setStep] = useState<Step>("idle");
  const [person, setPerson] = useState("");
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const voice = state.voice;
  if (!voice) return null;

  const others = (voice.voices ?? []).filter((n) => n !== "owner");

  const runOwner = async () => {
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
    setResult(
      failed
        ? { ok: false, text: failed }
        : { ok: true, text: "Done. I listen only to you, and you can talk over me." },
    );
    void state.refresh();
  };

  const runPerson = async () => {
    const name = person.trim();
    if (!name) return;
    setResult(null);
    setStep("person");
    const done = await window.void.voiceAddPerson(name);
    setStep("idle");
    setResult(
      done.ok
        ? { ok: true, text: `Done. ${name} can talk to me too.` }
        : { ok: false, text: done.error },
    );
    if (done.ok) setPerson("");
    void state.refresh();
  };

  return (
    <div className="voice-setup" data-testid="voice-setup">
      <h3>Know my voice</h3>
      <p className="hint">
        {voice.knows_owner
          ? "V.O.I.D. listens only to allowed voices. Noise and other people are dropped before words are read. You can interrupt by talking."
          : "Until this is done, V.O.I.D. does not listen while it is talking, so it cannot hear itself. After it, you can interrupt by talking, and only your voice is used for speech recognition."}
      </p>
      {step === "owner" && (
        <blockquote role="status">
          <strong>Microphone on. Read this aloud, in your normal voice, from where you usually sit:</strong>
          <span>{READ_ALOUD}</span>
          <span className="muted">It goes on by itself when it has heard enough.</span>
        </blockquote>
      )}
      {step === "own" && (
        <blockquote role="status">
          <strong>Now stay quiet. V.O.I.D. is talking, and listening to how it sounds here.</strong>
        </blockquote>
      )}
      {step === "person" && (
        <blockquote role="status">
          <strong>Microphone on. Have {person.trim() || "them"} read this aloud:</strong>
          <span>{READ_ALOUD}</span>
          <span className="muted">It goes on by itself when it has heard enough.</span>
        </blockquote>
      )}
      {result && (
        <p className={result.ok ? "hint" : "notice-inline"} role="status">
          {result.text}
        </p>
      )}
      <div className="button-row">
        {step === "idle" ? (
          <button type="button" disabled={!voice.can_learn || voice.muted} onClick={() => void runOwner()}>
            {voice.knows_owner ? "Teach my voice again" : "Start voice setup (1 minute)"}
          </button>
        ) : (
          <button type="button" className="ghost" onClick={() => void window.void.voiceCancel()}>
            Stop
          </button>
        )}
        {voice.knows_owner && step === "idle" && (
          <button type="button" className="ghost" onClick={() => void window.void.voiceForget().then(() => state.refresh())}>
            Forget all voices
          </button>
        )}
      </div>

      {voice.knows_owner && step === "idle" && (
        <div className="voice-others" data-testid="voice-others">
          <h3>Other voices</h3>
          <p className="hint">Add someone who may also talk to V.O.I.D. They read the same sentences. TV and strangers stay ignored.</p>
          <div className="button-row">
            <input
              aria-label="Name of the person"
              placeholder="Name"
              value={person}
              maxLength={40}
              onChange={(e) => setPerson(e.target.value)}
              disabled={voice.muted || !voice.can_learn}
            />
            <button
              type="button"
              disabled={!person.trim() || voice.muted || !voice.can_learn}
              onClick={() => void runPerson()}
            >
              Add this voice
            </button>
          </div>
          {others.length > 0 && (
            <ul className="voice-list">
              {others.map((name) => (
                <li key={name}>
                  <span>{name}</span>
                  <button
                    type="button"
                    className="ghost small"
                    aria-label={`Forget ${name}`}
                    onClick={() => void window.void.voiceRemovePerson(name).then(() => state.refresh())}
                  >
                    Forget
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {!voice.can_learn && <p className="hint">The voice model is missing. Run scripts\setup_voice.py once.</p>}
    </div>
  );
}
