import { useState } from "react";
import type { VoidState } from "../useVoid";

type Step = "idle" | "owner" | "own" | "person";

/** Long read covering normal / softer / firmer delivery so pitch + volume notes are real. */
const READ_ALOUD = (
  <>
    Good evening. I am going to talk for about half a minute in my normal speaking voice, so you learn exactly how I
    sound — my pitch, my volume, and the way I finish a sentence. Most days I ask about films, the news, and whatever I
    am working on. Sometimes I change my mind in the middle of a sentence, and then I say: no, wait, that is not what I
    meant. Open the last file, tell me the time, and remind me what we decided yesterday.
    {" "}
    Now a little quieter, as if we were in the same room: I want you to ignore your own speaker completely and listen
    only to me. When I say stop, I mean stop. When you are talking, keep talking — do not cut yourself off because you
    heard your own voice.
    {" "}
    And a little clearer: Formula One versus MotoGP, research that properly, remember my preferences, and answer in full
    sentences. That is enough. Thank you.
  </>
);

/** Teaches V.O.I.D. allowed voices. Nothing is recorded to disk — only voiceprints and pitch/level notes. */
export function VoiceSetup({ state }: { state: VoidState }) {
  const [step, setStep] = useState<Step>("idle");
  const [person, setPerson] = useState("");
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const voice = state.voice;
  if (!voice) return null;

  const others = (voice.voices ?? []).filter((n) => n !== "owner");

  const runOwner = async () => {
    setResult(null);
    // Always wipe the old map so a relearn is clean — stale prints were letting VOID cut itself off.
    const wiped = await window.void.voiceForget();
    if (!wiped.ok) {
      setResult({ ok: false, text: wiped.error });
      return;
    }
    await state.refresh();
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
        : {
            ok: true,
            text:
              "Done. Fresh voice map with your pitch and volume notes — I listen only to you, and I will not cut myself off mid-sentence.",
          },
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
          ? "V.O.I.D. listens only to allowed voices. Say stop to cut a reply. Re-run setup anytime — it wipes the old map and records a fresh pitch/volume note of you."
          : "Complete voice setup once: read the full passage (normal, then a little quieter, then clearer). VOID then speaks while you stay silent so it learns its own room echo — and never treats that as you."}
      </p>
      {step === "owner" && (
        <blockquote role="status">
          <strong>Microphone on. Read this entire passage aloud from where you usually sit:</strong>
          <span>{READ_ALOUD}</span>
          <span className="muted">Keep going until it advances by itself — it needs the full note, not a short clip.</span>
        </blockquote>
      )}
      {step === "own" && (
        <blockquote role="status">
          <strong>Now stay completely quiet. V.O.I.D. is talking at normal volume and learning how it sounds in this room.</strong>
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
            {voice.knows_owner ? "Teach my voice again (wipe + relearn)" : "Start voice setup (~1 minute)"}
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
