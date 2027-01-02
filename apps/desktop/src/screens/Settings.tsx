import { useEffect, useState, type ReactNode } from "react";
import type { Preferences } from "@void/contracts";
import type { ShellInfo } from "../../electron/bridge";
import { latestFrames, onFrames, type FrameSnapshot } from "../core/frames";
import { modelName, models } from "../models";
import { PALETTE_LABELS, PALETTES, usePrefersReducedMotion, type Appearance } from "../settings";
import { useStore } from "../store";
import { UpdateSettings } from "../UpdateNotice";
import type { VoidState } from "../useVoid";
import { Library } from "./models/Library";
import { Unavailable } from "./Unavailable";
import { VoiceSetup } from "./VoiceSetup";

const ROWS = { talk: "Language models", picture: "Picture models", video: "Video models" } as const;

function Row({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div className="kv-row">
      <dt>{k}</dt>
      <dd>{children}</dd>
    </div>
  );
}

interface Props {
  state: VoidState;
  appearance: Appearance;
  setAppearance: (patch: Partial<Appearance>) => void;
  orbEnabled: boolean;
  setOrb: (enabled: boolean) => void;
}

export function Settings({ state, appearance, setAppearance, orbEnabled, setOrb }: Props) {
  const [frames, setFrames] = useState<FrameSnapshot | null>(latestFrames());
  const [info, setInfo] = useState<ShellInfo | null>(null);
  const systemReduced = usePrefersReducedMotion();
  useEffect(() => onFrames(setFrames), []);
  useEffect(() => {
    void window.void.shellInfo().then((r) => r.ok && setInfo(r.value));
  }, []);
  const caps = state.caps;
  const known = useStore(models);
  const companion = state.companion;
  const prefer = (patch: Partial<Preferences>) => {
    if (companion) void window.void.setCompanion({ ...companion.preferences, ...patch }).then(() => state.refresh());
  };

  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Settings</h1>
      </header>

      <section className="card" aria-labelledby="appearance-h">
        <h2 id="appearance-h">Appearance</h2>
        <div className="form-grid">
          <label className="check">
            <input type="checkbox" checked={appearance.enable3d} onChange={(e) => setAppearance({ enable3d: e.target.checked })} />
            3D brain view
          </label>
          <span className="hint">On at start. Off shows status as text only and uses no GPU.</span>

          <label htmlFor="display">Show</label>
          <select id="display" value={appearance.display} onChange={(e) => setAppearance({ display: e.target.value === "face" ? "face" : "brain" })}>
            <option value="brain">Brain</option>
            <option value="face">VOID Persona: speaks with V.O.I.D.&apos;s voice</option>
          </select>

          <label htmlFor="motion">Motion</label>
          <select id="motion" value={appearance.motion} onChange={(e) => setAppearance({ motion: e.target.value as Appearance["motion"] })}>
            <option value="system">Follow Windows ({systemReduced ? "reduced" : "full"})</option>
            <option value="reduced">Reduced: redraw only on state change</option>
            <option value="full">Full animation</option>
          </select>

          <label htmlFor="fps">Frame rate cap</label>
          <select id="fps" value={appearance.fps} onChange={(e) => setAppearance({ fps: Number(e.target.value) === 60 ? 60 : 30 })}>
            <option value={30}>30 fps</option>
            <option value={60}>60 fps</option>
          </select>

          <label className="check">
            <input
              type="checkbox"
              checked={appearance.lowPowerDuringRuns}
              onChange={(e) => setAppearance({ lowPowerDuringRuns: e.target.checked })}
            />
            Low-power brain while the model is working
          </label>
          <span className="hint">30 fps and half the particles during runs, leaving the GPU to Ollama.</span>

          <label htmlFor="palette">Colour</label>
          <select
            id="palette"
            value={appearance.palette}
            onChange={(e) => setAppearance({ palette: e.target.value as Appearance["palette"] })}
          >
            {PALETTES.map((id) => (
              <option key={id} value={id}>
                {PALETTE_LABELS[id]}
              </option>
            ))}
          </select>

          <label htmlFor="intensity">Visual intensity</label>
          <input
            id="intensity"
            type="range"
            min={0.2}
            max={1}
            step={0.05}
            value={appearance.intensity}
            onChange={(e) => setAppearance({ intensity: Number(e.target.value) })}
          />

          <label className="check">
            <input type="checkbox" checked={orbEnabled} onChange={(e) => setOrb(e.target.checked)} />
            Ambient orb (opens with V.O.I.D.; follows Brain or Persona)
          </label>
          <span className="hint">A small always-on-top brain in the corner of the screen. Also in the tray menu.</span>
        </div>
      </section>

      <section className="card" aria-labelledby="library-h">
        <h2 id="library-h">Models</h2>
        <Library />
      </section>

      <section className="card" aria-labelledby="privacy-h">
        <h2 id="privacy-h">Privacy</h2>
        {caps ? (
          <dl className="kv">
            <Row k="Runtime">
              {caps.runtime}
              {caps.runtime_is_fixture ? " (fixture: no model is called)" : ""}
            </Row>
            <Row k="Default model">{modelName(caps.default_model, known)}</Row>
            {(["talk", "picture", "video"] as const).map((kind) => (
              <Row key={kind} k={ROWS[kind]}>
                {known.filter((m) => m.kind === kind && m.ready).map((m) => m.name).join(", ") || "None yet. Fetch one under Models"}
              </Row>
            ))}
            <Row k="Privacy mode">{caps.privacy_mode}: models run only on this PC through local Ollama</Row>
          </dl>
        ) : (
          <p className="muted">Unavailable while the API is unreachable.</p>
        )}
        <p className="hint">
          The list under the message box picks a model for the chat, for pictures and for videos. Auto takes the one set under Models for what you ask. Spoken
          conversations stay on the model for talking, so they do not wait for a second one to load. Remote access is not on yet.
        </p>
      </section>

      <section className="card" aria-labelledby="companion-h">
        <h2 id="companion-h">Gaming and notifications</h2>
        {companion ? (
          <>
            <div className="form-grid">
              <label htmlFor="power">Low power</label>
              <select id="power" value={companion.preferences.power} onChange={(e) => prefer({ power: e.target.value as Preferences["power"] })}>
                <option value="auto">Automatic: when a game or editor needs the GPU</option>
                <option value="low">Always</option>
                <option value="full">Never</option>
              </select>
              <span className="hint under">
                {companion.low_power ? `On now${companion.because ? `, for ${companion.because}` : ""}. ` : "Off now. "}
                {modelName(companion.low_power_model, known)} answers, then leaves the GPU; speech recognition runs on the processor.
              </span>
              <label className="check">
                <input type="checkbox" checked={companion.preferences.announce} onChange={(e) => prefer({ announce: e.target.checked })} />
                Tell me aloud when a notification comes in
              </label>
              <span className="hint">
                Apps, Phone Link, Bluetooth, system and hardware toasts. Only the app is named until you say yes. Waits until a
                voice conversation ends; silent while muted, locked, or in a call.
              </span>
              <label className="check">
                <input
                  type="checkbox"
                  checked={companion.preferences.listen_for_answer}
                  onChange={(e) => prefer({ listen_for_answer: e.target.checked })}
                />
                Listen for my answer
              </label>
              <span className="hint">After asking, the microphone opens for up to 8 seconds. Who it is from is read only if you say yes.</span>
              <label className="check">
                <input type="checkbox" checked={companion.preferences.learn} onChange={(e) => prefer({ learn: e.target.checked })} />
                Learn from our conversations
              </label>
              <span className="hint">
                When it is quiet, V.O.I.D. keeps lasting facts and preferences you mentioned. They stay on this PC, are marked
                “learned” on the Memory page, and can be changed or deleted there.
              </span>
            </div>
            {companion.notice_access !== "allowed" && (
              <p className="notice-inline">Windows notification access: {companion.notice_access}.</p>
            )}
          </>
        ) : (
          <p className="muted">Unavailable while the API is unreachable.</p>
        )}
      </section>

      <section className="card" aria-labelledby="updates-h">
        <h2 id="updates-h">Updates</h2>
        <UpdateSettings runs={state.core.runs.length} />
      </section>

      <section className="card" aria-labelledby="diag-h">
        <h2 id="diag-h">Diagnostics</h2>
        <dl className="kv">
          <Row k="API">{state.apiError ?? (state.health ? state.health.status : "checking")}</Row>
          {state.health?.components.map((c) => (
            <Row key={c.name} k={c.name}>
              {c.status}
              {c.detail ? `: ${c.detail}` : ""}
            </Row>
          ))}
          <Row k="Event stream">{state.connection}</Row>
          <Row k="Core frame rate">
            {frames
              ? `${frames.avgFps} fps average, p95 ${frames.p95Ms} ms, ${frames.particles.toLocaleString()} particles (measured ${new Date(frames.at).toLocaleTimeString()})`
              : appearance.enable3d
                ? "No measurement yet (first window is 10 s; reduced motion does not measure)"
                : "3D core is off"}
          </Row>
          <Row k="GPU">{frames?.gpu ?? "unknown until the core renders"}</Row>
          <Row k="Desktop shell">{info ? `V.O.I.D. ${info.version}, Electron ${info.electron}` : "-"}</Row>
          <Row k="Logs">
            <code>{info?.logDir ?? "-"}</code>
          </Row>
        </dl>
      </section>

      <section className="card" aria-labelledby="access-h">
        <h2 id="access-h">App access</h2>
        <p className="hint">
          Installed apps, Grant / Revoke, and security policy live on the <strong>Permissions</strong> tab in the left
          rail — not here. Default is deny; VOID will not open an app until you Grant it.
        </p>
      </section>

      <section className="card" aria-labelledby="voice-h">
        <h2 id="voice-h">Voice</h2>
        {state.voice ? (
          <>
            <dl className="kv">
              <Row k="Speech recognition">
                {state.voice.asr_available ? `${state.voice.asr_model} (local, on this PC)` : "unavailable, so voice input is off"}
              </Row>
              <Row k="Speech output">{state.voice.tts_available ? `${state.voice.tts_voice} (local, on this PC)` : "unavailable"}</Row>
              <Row k="Microphone">{state.voice.microphone ?? "none found"}</Row>
              <Row k="Now">{state.voice.muted ? "muted" : state.voice.listening ? "listening" : state.voice.speaking ? "speaking" : "idle"}</Row>
            </dl>
            <label className="check">
              <input
                type="checkbox"
                checked={state.voice.muted}
                onChange={(e) => {
                  void window.void.setMuted(e.target.checked).then(() => void state.refresh());
                }}
              />
              Mute voice (microphone and speech off)
            </label>
            <p className="hint">
              The voice button starts a conversation: talk, pause, and V.O.I.D. acts and answers aloud. The microphone
              button only dictates into the message box.
            </p>
            <VoiceSetup state={state} />
          </>
        ) : (
          <p className="muted">Unavailable while the API is unreachable.</p>
        )}
      </section>
      <Unavailable title="Remote access" phase="Phase 8" summary="Phone access over a private network with separate device credentials." />
    </div>
  );
}
