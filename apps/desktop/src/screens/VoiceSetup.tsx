import { useState } from "react";
import type { VoidState } from "../useVoid";

type Step = "idle" | "owner" | "commands" | "own" | "stoptest" | "person";
type Found = { ok: boolean; text: string };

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

const STEPS: { step: Exclude<Step, "idle" | "person">; label: string }[] = [
  { step: "owner", label: "Your voice" },
  { step: "commands", label: "Your orders" },
  { step: "own", label: "V.O.I.D.'s voice" },
  { step: "stoptest", label: "Interrupt test" },
];

/** The voice test. Nothing is recorded to disk — only voiceprints and pitch/level notes. */
export function VoiceSetup({ state }: { state: VoidState }) {
  const [step, setStep] = useState<Step>("idle");
  const [person, setPerson] = useState("");
  const [found, setFound] = useState<Found[]>([]);
  const [result, setResult] = useState<Found | null>(null);
  const voice = state.voice;
  if (!voice) return null;

  const others = (voice.voices ?? []).filter((n) => n !== "owner");
  const reading = step === "owner" || step === "commands" || step === "person";

  const run = async (steps: Exclude<Step, "idle" | "person">[]): Promise<boolean> => {
    for (const s of steps) {
      setStep(s);
      const r = await window.void.voiceLearn(s);
      if (!r.ok) {
        setResult({ ok: false, text: r.error });
        return false;
      }
      const { check, check_ok } = r.value;
      if (check) setFound((f) => [...f, { ok: check_ok !== false, text: check }]);
    }
    return true;
  };

  const runAll = async () => {
    setResult(null);
    setFound([]);
    // Always wipe the old map so a relearn is clean — stale prints were letting VOID cut itself off.
    const wiped = await window.void.voiceForget();
    if (!wiped.ok) {
      setResult({ ok: false, text: wiped.error });
      return;
    }
    await state.refresh();
    const ok = await run(["owner", "commands", "own", "stoptest"]);
    setStep("idle");
    if (ok) setResult({ ok: true, text: "Voice test complete. I listen only to allowed voices, and never to myself." });
    void state.refresh();
  };

  const runStopTest = async () => {
    setResult(null);
    setFound([]);
    await run(["stoptest"]);
    setStep("idle");
  };

  const runPerson = async () => {
    const name = person.trim();
    if (!name) return;
    setResult(null);
    setFound([]);
    setStep("person");
    const done = await window.void.voiceAddPerson(name);
    setStep("idle");
    setResult(done.ok ? { ok: true, text: `Done. ${name} can talk to me too.` } : { ok: false, text: done.error });
    if (done.ok) setPerson("");
    void state.refresh();
  };

  const current = STEPS.findIndex((s) => s.step === step);

  return (
    <div className="voice-setup" data-testid="voice-setup">
      <h3>Know my voice</h3>
      <p className="hint">
        {voice.knows_owner
          ? "V.O.I.D. listens only to allowed voices, never to itself. Run the full test again anytime — it wipes the old map first."
          : "A four-part test, about two minutes: read a passage, say the orders, stay quiet while V.O.I.D. learns its own voice, then interrupt it. Nothing ends while you are still talking."}
      </p>
      {current >= 0 && (
        <ol className="voice-steps" aria-label="Voice test progress">
          {STEPS.map((s, i) => (
            <li key={s.step} className={i < current ? "done" : i === current ? "active" : ""}>
              {s.label}
            </li>
          ))}
        </ol>
      )}
      {step === "owner" && (
        <blockquote role="status">
          <strong>Microphone on. Read this whole passage aloud from where you usually sit:</strong>
          <span>{READ_ALOUD}</span>
          <span className="muted">
            Take your time — it waits until you finish and go quiet. Press Done if you have read it all.
          </span>
        </blockquote>
      )}
      {step === "commands" && (
        <blockquote role="status">
          <strong>Now say each of these once, in your normal voice, with a short pause between them:</strong>
          <span>“Stop.” … “Wait.” … “Hold on.” … “VOID, stop.”</span>
          <span className="muted">Press Done when you have said all four.</span>
        </blockquote>
      )}
      {step === "own" && (
        <blockquote role="status">
          <strong>Stay completely quiet. V.O.I.D. is talking at normal volume and learning how it sounds in this room.</strong>
        </blockquote>
      )}
      {step === "stoptest" && (
        <blockquote role="status">
          <strong>V.O.I.D. will talk now. Interrupt it whenever you like by saying “stop” in your normal voice.</strong>
          <span className="muted">No need to shout or wait for a pause.</span>
        </blockquote>
      )}
      {step === "person" && (
        <blockquote role="status">
          <strong>Microphone on. Have {person.trim() || "them"} read this aloud:</strong>
          <span>{READ_ALOUD}</span>
          <span className="muted">It waits until they finish and go quiet. Press Done when they have read it all.</span>
        </blockquote>
      )}
      {found.length > 0 && (
        <ul className="voice-checks">
          {found.map((f, i) => (
            <li key={i} className={f.ok ? "hint" : "notice-inline"}>
              {f.text}
            </li>
          ))}
        </ul>
      )}
      {result && (
        <p className={result.ok ? "hint" : "notice-inline"} role="status">
          {result.text}
        </p>
      )}
      <div className="button-row">
        {step === "idle" ? (
          <>
            <button type="button" className="primary small" disabled={!voice.can_learn || voice.muted} onClick={() => void runAll()}>
              {voice.knows_owner ? "Run the full voice test again" : "Start the voice test (~2 minutes)"}
            </button>
            {voice.knows_owner && (
              <button type="button" className="ghost" disabled={voice.muted} onClick={() => void runStopTest()}>
                Interrupt test only
              </button>
            )}
          </>
        ) : (
          <>
            {reading && (
              <button type="button" className="primary small" onClick={() => void window.void.voiceLearn("finish")}>
                Done
              </button>
            )}
            <button type="button" className="ghost" onClick={() => void window.void.voiceCancel()}>
              Cancel
            </button>
          </>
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
          <p className="hint">Add someone who may also talk to V.O.I.D. They read the same passage. TV and strangers stay ignored.</p>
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
              className="primary small"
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
