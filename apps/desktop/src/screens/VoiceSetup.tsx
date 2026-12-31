import { useState } from "react";
import type { VoidState } from "../useVoid";

type TestStep = "owner" | "commands" | "own" | "stoptest";
type Step = "idle" | TestStep | "person" | "who";
type Found = { ok: boolean; text: string };

/** At least this many places for voices are shown, so it is plain that others can be added. */
const PLACES = 3;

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

const STEPS: { step: TestStep; label: string }[] = [
  { step: "owner", label: "Your voice" },
  { step: "commands", label: "Short words" },
  { step: "own", label: "V.O.I.D.'s voice" },
  { step: "stoptest", label: "Talk over it" },
];

const ALL: TestStep[] = STEPS.map((s) => s.step);

/** Teaching V.O.I.D. voices. Nothing is recorded to disk — only voiceprints and pitch/level notes. */
export function VoiceSetup({ state }: { state: VoidState }) {
  const [step, setStep] = useState<Step>("idle");
  const [person, setPerson] = useState("");
  const [reader, setReader] = useState("");
  const [adding, setAdding] = useState(false);
  const [forgetting, setForgetting] = useState(false);
  const [found, setFound] = useState<Found[]>([]);
  const [result, setResult] = useState<Found | null>(null);
  const voice = state.voice;
  if (!voice) return null;

  const known = voice.knows_owner;
  const others = (voice.voices ?? []).filter((n) => n !== "owner");
  const free = Math.max(1, PLACES - 1 - others.length);
  const reading = step === "owner" || step === "commands" || step === "person" || step === "who";
  const ready = voice.can_learn && !voice.muted;

  const begin = () => {
    setResult(null);
    setFound([]);
    setForgetting(false);
  };

  const run = async (steps: (TestStep | "who")[]): Promise<boolean> => {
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

  const runSteps = async (steps: (TestStep | "who")[], done?: string) => {
    begin();
    // What it knew stays until the new voice is learned, so a test that was broken off changes nothing.
    const ok = await run(steps);
    setStep("idle");
    if (ok && done) setResult({ ok: true, text: done });
    void state.refresh();
  };

  const runPerson = async (name: string) => {
    if (!name) return;
    begin();
    setReader(name);
    setStep("person");
    const r = await window.void.voiceAddPerson(name);
    setStep("idle");
    if (r.ok) {
      if (r.value.check) setFound([{ ok: r.value.check_ok !== false, text: r.value.check }]);
      setPerson("");
      setAdding(false);
    }
    setResult(r.ok ? { ok: true, text: `Done. I know ${name}'s voice now.` } : { ok: false, text: r.error });
    void state.refresh();
  };

  const forgetAll = async () => {
    begin();
    const r = await window.void.voiceForget();
    if (!r.ok) setResult({ ok: false, text: r.error });
    void state.refresh();
  };

  const current = STEPS.findIndex((s) => s.step === step);

  return (
    <div className="voice-setup" data-testid="voice-setup">
      <h3>Voices I know</h3>
      <p className="hint">
        {known
          ? "I tell these voices apart, hear them over my own, and leave the television and strangers out."
          : "Teach me your voice in four short steps, about two minutes. Then I hear you over my own voice, and leave the television and strangers out."}
      </p>

      <ul className="voice-people" data-testid="voice-people">
        <li className={known ? "known" : ""}>
          <strong>You</strong>
          <span className="muted">{known ? "known" : "not taught yet"}</span>
          {known && step === "idle" && (
            <button type="button" className="ghost small" disabled={!ready} onClick={() => void runSteps(ALL, "Done. I know your voice again.")}>
              Teach again
            </button>
          )}
        </li>
        {others.map((name) => (
          <li key={name} className="known">
            <strong>{name}</strong>
            <span className="muted">known</span>
            {step === "idle" && (
              <span className="voice-person-actions">
                <button type="button" className="ghost small" disabled={!ready} aria-label={`Teach ${name}'s voice again`} onClick={() => void runPerson(name)}>
                  Teach again
                </button>
                <button
                  type="button"
                  className="ghost small"
                  aria-label={`Forget ${name}`}
                  onClick={() => void window.void.voiceRemovePerson(name).then(() => state.refresh())}
                >
                  Forget
                </button>
              </span>
            )}
          </li>
        ))}
        {Array.from({ length: free }, (_, i) => (
          <li key={`free-${i}`} className="empty">
            <strong>Someone else</strong>
            {i === 0 && adding ? (
              <form
                className="voice-add"
                onSubmit={(e) => {
                  e.preventDefault();
                  void runPerson(person.trim());
                }}
              >
                <input
                  autoFocus
                  aria-label="Name of the person"
                  placeholder="Name"
                  value={person}
                  maxLength={40}
                  onChange={(e) => setPerson(e.target.value)}
                />
                <button type="submit" className="primary small" disabled={!person.trim() || !ready || step !== "idle"}>
                  Start
                </button>
                <button type="button" className="ghost small" onClick={() => setAdding(false)}>
                  Not now
                </button>
              </form>
            ) : (
              <button
                type="button"
                className="ghost small"
                disabled={!known || !ready || step !== "idle"}
                title={known ? undefined : "Teach your own voice first"}
                onClick={() => setAdding(true)}
              >
                + Add a voice
              </button>
            )}
          </li>
        ))}
      </ul>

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
          <span className="muted">Short words sound different from sentences. Press Done when you have said all four.</span>
        </blockquote>
      )}
      {step === "own" && (
        <blockquote role="status">
          <strong>Stay quiet for a moment. V.O.I.D. is talking and learning how it sounds in this room.</strong>
        </blockquote>
      )}
      {step === "stoptest" && (
        <blockquote role="status">
          <strong>V.O.I.D. is talking. Talk over it whenever you like, with any words, in your normal voice.</strong>
          <span className="muted">For example: “Actually, tell me about the weather instead.” No need to shout or to wait for a pause.</span>
        </blockquote>
      )}
      {step === "person" && (
        <blockquote role="status">
          <strong>Microphone on. Have {reader} read this aloud:</strong>
          <span>{READ_ALOUD}</span>
          <span className="muted">It waits until they finish and go quiet. Press Done when they have read it all.</span>
        </blockquote>
      )}
      {step === "who" && (
        <blockquote role="status">
          <strong>Microphone on. Say a sentence, whoever you are.</strong>
          <span className="muted">V.O.I.D. tells you whose voice it was.</span>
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
        {step !== "idle" ? (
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
        ) : known ? (
          <>
            <button type="button" className="primary small" disabled={!ready} onClick={() => void runSteps(["stoptest"])}>
              Try talking over me
            </button>
            <button type="button" className="ghost" disabled={!ready} onClick={() => void runSteps(["who"])}>
              Whose voice is this?
            </button>
            {forgetting ? (
              <>
                <button type="button" className="ghost" onClick={() => void forgetAll()}>
                  Yes, forget every voice
                </button>
                <button type="button" className="ghost" onClick={() => setForgetting(false)}>
                  Keep them
                </button>
              </>
            ) : (
              <button type="button" className="ghost" onClick={() => setForgetting(true)}>
                Forget all voices
              </button>
            )}
          </>
        ) : (
          <button type="button" className="primary small" disabled={!ready} onClick={() => void runSteps(ALL, "Done. I know your voice.")}>
            Teach me your voice (~2 minutes)
          </button>
        )}
      </div>
      {!voice.can_learn && <p className="hint">The voice model is missing. Run scripts\setup_voice.py once.</p>}
    </div>
  );
}
