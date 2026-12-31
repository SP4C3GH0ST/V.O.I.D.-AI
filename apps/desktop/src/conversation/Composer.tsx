import { ArrowUp, Brain, FileText, Gauge, Mic, Paperclip, Square, Volume2, VolumeX, X, Zap } from "lucide-react";
import { useLayoutEffect, type KeyboardEvent, type RefObject } from "react";
import { MAX_MESSAGE_CHARS } from "../../electron/bridge";
import { ChatPermissionsMenu } from "./ChatPermissions";
import { ModelPick } from "./ModelPick";
import type { Mode, ModeId } from "./modes";

const ICONS: Record<ModeId, typeof Zap> = { quick: Zap, balanced: Gauge, deep: Brain };

interface Props {
  inputRef: RefObject<HTMLTextAreaElement | null>;
  draft: string;
  setDraft: (text: string) => void;
  mode: Mode;
  modes: readonly { id: ModeId; label: string }[];
  setMode: (id: ModeId) => void;
  models: readonly string[];
  model: string;
  setModel: (model: string) => void;
  available: boolean;
  busy: boolean;
  running: boolean;
  voice: { muted: boolean; listening: boolean; speaking: boolean; asrAvailable: boolean };
  onSend: () => void;
  onStop: () => void;
  /** A hands-free conversation is on; it owns the microphone. */
  talking: boolean;
  onMicToggle: () => void;
  onMuteToggle: () => void;
  onStopSpeaking: () => void;
  attachments: readonly { path: string; name: string }[];
  onAttach: () => void;
  onDetach: (path: string) => void;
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
      {p.attachments.length > 0 && (
        <div className="composer-files">
          {p.attachments.map((file) => (
            <span key={file.path} className="composer-file">
              <FileText size={13} aria-hidden />
              <span>{file.name}</span>
              <button type="button" className="icon-btn" aria-label={`Remove ${file.name}`} onClick={() => p.onDetach(file.path)}>
                <X size={12} aria-hidden />
              </button>
            </span>
          ))}
        </div>
      )}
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
        <button type="button" className="icon-btn" aria-label="Add file" title="Add a file of any format" onClick={p.onAttach}>
          <Paperclip size={16} aria-hidden />
        </button>
        <ChatPermissionsMenu />
        <ModelPick models={p.models} value={p.model} onChange={p.setModel} />
        <fieldset className="modes">
          <legend className="sr-only">Reply mode</legend>
          {p.modes.map((m) => {
            const Icon = ICONS[m.id];
            return (
              <label key={m.id} className={m.id === p.mode.id ? "mode active" : "mode"} title={m.id === p.mode.id ? p.mode.hint : m.label}>
                <input type="radio" name="mode" className="sr-only" checked={m.id === p.mode.id} onChange={() => p.setMode(m.id)} />
                <Icon size={14} aria-hidden />
                <span>{m.label}</span>
              </label>
            );
          })}
        </fieldset>
        <span className="composer-hint">
          {p.voice.listening && !p.talking
            ? "Listening… I send it when you pause."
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
          aria-label={p.voice.listening ? "Stop listening" : "Speak a message"}
          aria-pressed={p.voice.listening}
          title={p.voice.muted ? "Voice is muted" : p.voice.listening ? "Cancel" : "Speak a message: it is sent when you pause, and answered aloud"}
          disabled={p.talking || p.voice.muted || !p.voice.asrAvailable || (p.running && !p.voice.listening)}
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
        {p.running ? (
          <button type="button" className="send stop-reply" aria-label="Stop reply" title="Stop reply" onClick={p.onStop}>
            <Square size={14} fill="currentColor" aria-hidden />
          </button>
        ) : (
          <button type="submit" className="send" aria-label="Send" title="Send (Enter)" disabled={(!p.draft.trim() && p.attachments.length === 0) || p.busy}>
            <ArrowUp size={18} aria-hidden />
          </button>
        )}
      </div>
    </form>
  );
}
