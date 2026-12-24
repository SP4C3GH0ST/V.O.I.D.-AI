import { ArrowUp, AudioLines, Brain, Gauge, Mic, Square, Volume2, VolumeX, Zap } from "lucide-react";
import { useLayoutEffect, type KeyboardEvent, type RefObject } from "react";
import { MAX_MESSAGE_CHARS } from "../../electron/bridge";
import type { Mode, ModeId } from "./modes";

const ICONS: Record<ModeId, typeof Zap> = { quick: Zap, balanced: Gauge, deep: Brain };

interface Props {
  inputRef: RefObject<HTMLTextAreaElement | null>;
  draft: string;
  setDraft: (text: string) => void;
  mode: Mode;
  modes: readonly Mode[];
  setMode: (id: ModeId) => void;
  available: boolean;
  busy: boolean;
  running: boolean;
  voice: { muted: boolean; listening: boolean; speaking: boolean; asrAvailable: boolean };
  onSend: () => void;
  onStop: () => void;
  /** A hands-free conversation is on; it owns the microphone. */
  talking: boolean;
  onTalk: () => void;
  onMicToggle: () => void;
  onMuteToggle: () => void;
  onStopSpeaking: () => void;
}

export function Composer(p: Props) {
  // Grow with the text up to the CSS max-height, then scroll inside.
  useLayoutEffect(() => {
    const el = p.inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [p.draft, p.inputRef]);

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      p.onSend();
    }
  };
  const left = MAX_MESSAGE_CHARS - p.draft.length;

  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        p.onSend();
      }}
    >
      <label className="sr-only" htmlFor="composer">
        Message V.O.I.D.
      </label>
      <textarea
        id="composer"
        ref={p.inputRef}
        value={p.draft}
        onChange={(e) => p.setDraft(e.target.value)}
        onKeyDown={onKey}
        placeholder={p.available ? "Message V.O.I.D." : "The local model is not ready yet"}
        maxLength={MAX_MESSAGE_CHARS}
        rows={1}
      />
      <div className="composer-bar">
        <fieldset className="modes">
          <legend className="sr-only">Reply mode</legend>
          {p.modes.map((m) => {
            const Icon = ICONS[m.id];
            return (
              <label key={m.id} className={m.id === p.mode.id ? "mode active" : "mode"} title={m.hint}>
                <input type="radio" name="mode" className="sr-only" checked={m.id === p.mode.id} onChange={() => p.setMode(m.id)} />
                <Icon size={14} aria-hidden />
                {m.label}
              </label>
            );
          })}
        </fieldset>
        <span className="composer-hint">
          {p.voice.listening && !p.talking
            ? "Listening… tap the microphone again to finish."
            : left < 1000
              ? `${left} characters left`
              : p.mode.hint}
        </span>
        {p.voice.speaking && !p.talking && (
          <button type="button" className="icon-btn" aria-label="Stop speaking" title="Stop speaking (barge-in)" onClick={p.onStopSpeaking}>
            <Square size={13} fill="currentColor" aria-hidden />
          </button>
        )}
        <button
          type="button"
          className={`icon-btn ${p.voice.listening && !p.talking ? "voice-on" : ""}`}
          aria-label={p.voice.listening ? "Stop listening" : "Dictate"}
          aria-pressed={p.voice.listening}
          title={p.voice.muted ? "Voice is muted" : p.voice.listening ? "Stop and transcribe" : "Dictate: tap, speak, tap again, then edit and send"}
          disabled={p.talking || p.voice.muted || !p.voice.asrAvailable}
          onClick={p.onMicToggle}
        >
          <Mic size={16} aria-hidden />
        </button>
        <button
          type="button"
          className="icon-btn"
          aria-label={p.voice.muted ? "Unmute voice" : "Mute voice"}
          aria-pressed={p.voice.muted}
          title={p.voice.muted ? "Unmute voice" : "Mute voice (microphone and speech off)"}
          onClick={p.onMuteToggle}
        >
          {p.voice.muted ? <VolumeX size={16} aria-hidden /> : <Volume2 size={16} aria-hidden />}
        </button>
        <button
          type="button"
          className={`icon-btn ${p.talking ? "voice-on" : ""}`}
          aria-label={p.talking ? "End voice conversation" : "Start voice conversation"}
          aria-pressed={p.talking}
          title={p.voice.muted ? "Voice is muted" : p.talking ? "End voice conversation" : "Voice conversation: talk, and hear the reply"}
          disabled={!p.talking && (p.voice.muted || p.voice.listening || p.running || !p.voice.asrAvailable || !p.available)}
          onClick={p.onTalk}
        >
          <AudioLines size={17} aria-hidden />
        </button>
        {p.running ? (
          <button type="button" className="send stop-reply" aria-label="Stop reply" title="Stop reply" onClick={p.onStop}>
            <Square size={14} fill="currentColor" aria-hidden />
          </button>
        ) : (
          <button type="submit" className="send" aria-label="Send" title="Send (Enter)" disabled={!p.draft.trim() || p.busy}>
            <ArrowUp size={18} aria-hidden />
          </button>
        )}
      </div>
    </form>
  );
}
