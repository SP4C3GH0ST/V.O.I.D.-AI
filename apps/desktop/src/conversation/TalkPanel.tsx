import { AudioLines, Ear, Mic, PhoneOff } from "lucide-react";
import type { TalkPhase } from "./useTalk";

const TEXT: Record<Exclude<TalkPhase, "off">, { title: string; hint: string }> = {
  listening: { title: "LISTENING", hint: "Speak freely. I answer when you pause." },
  working: { title: "PROCESSING", hint: "Mic live. Keep talking to add more." },
  speaking: { title: "TRANSMITTING", hint: "Mic live. Talk over me to interrupt." },
};
const CAPTION_CHARS = 170;

/** The end of a long text, from the start of a word. */
export function tail(text: string, max = CAPTION_CHARS): string {
  if (text.length <= max) return text;
  const cut = text.slice(-max);
  return `…${cut.slice(cut.indexOf(" ") + 1)}`;
}

interface Props {
  phase: TalkPhase;
  /** Why a conversation cannot start now, if it cannot. */
  blocked: string | null;
  /** Kept for callers; interrupt-by-talk always works via echo residual now. */
  duplex?: boolean;
  said: string;
  reply: string;
  /** The opening words, while they are spoken; the microphone opens after them. */
  greeting?: string | null;
  onStart: () => void;
  onInterrupt: () => void;
  onEnd: () => void;
}

/** One-to-one voice conversation over the 3D view — cyberpunk captions + controls. */
export function TalkPanel({ phase, blocked, said: heard, reply: answer, greeting = null, onStart, onInterrupt, onEnd }: Props) {
  // A new conversation does not open with the last lines of an older chat.
  const said = greeting ? "" : heard;
  const reply = greeting ?? answer;
  if (phase === "off") {
    return (
      <div className="talk-panel">
        <button type="button" className="talk-start" aria-label="Start voice conversation" disabled={blocked !== null} onClick={onStart}>
          <Mic size={18} aria-hidden /> Initiate link
        </button>
        {blocked && <span className="muted">{blocked}</span>}
      </div>
    );
  }
  const Icon = phase === "speaking" ? AudioLines : phase === "working" ? Ear : Mic;
  return (
    <div className={`talk-panel on cyber ${phase}`} data-testid="talk-panel" data-phase={phase}>
      <div className="talk-captions">
        {said && (
          <div className="talk-caption said">
            <span className="talk-tag">YOU // IN</span>
            <p>{tail(said)}</p>
          </div>
        )}
        {reply && (
          <div className="talk-caption reply">
            <span className="talk-tag">VOID // OUT</span>
            <p>{tail(reply)}</p>
          </div>
        )}
      </div>
      <div className="talk-row">
        <span className="talk-icon" aria-hidden>
          <Icon size={18} />
        </span>
        <div className="talk-text" role="status">
          <strong>{TEXT[phase].title}</strong>
          <span className="muted">{greeting && phase === "speaking" ? "One moment, then speak freely." : TEXT[phase].hint}</span>
        </div>
        {phase !== "listening" && (
          <button type="button" className="ghost small" onClick={onInterrupt}>
            Interrupt
          </button>
        )}
        <button type="button" className="talk-end" aria-label="End voice conversation" onClick={onEnd}>
          <PhoneOff size={15} aria-hidden /> End
        </button>
      </div>
    </div>
  );
}
