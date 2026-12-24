import { AudioLines, Ear, Mic, PhoneOff } from "lucide-react";
import type { TalkPhase } from "./useTalk";

const TEXT: Record<Exclude<TalkPhase, "off">, { title: string; hint: string }> = {
  listening: { title: "Listening", hint: "Just talk. I answer when you pause." },
  working: { title: "Thinking", hint: "Microphone on. Keep talking to add something." },
  speaking: { title: "Speaking", hint: "Microphone on. Talk over me to interrupt." },
};
const ONE_WAY = "Not listening while I talk. Voice setup in Settings changes that.";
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
  /** V.O.I.D. knows the owner's voice, so it can be interrupted by talking. */
  duplex: boolean;
  said: string;
  reply: string;
  onStart: () => void;
  onInterrupt: () => void;
  onEnd: () => void;
}

/** One-to-one voice conversation, over the 3D view. Everything said is also in the chat. */
export function TalkPanel({ phase, blocked, duplex, said, reply, onStart, onInterrupt, onEnd }: Props) {
  if (phase === "off") {
    return (
      <div className="talk-panel">
        <button type="button" className="talk-start" aria-label="Start voice conversation" disabled={blocked !== null} onClick={onStart}>
          <Mic size={18} aria-hidden /> Start conversation
        </button>
        {blocked && <span className="muted">{blocked}</span>}
      </div>
    );
  }
  const Icon = phase === "speaking" ? AudioLines : phase === "working" ? Ear : Mic;
  return (
    <div className={`talk-panel on ${phase}`} data-testid="talk-panel" data-phase={phase}>
      <div className="talk-captions">
        {said && <p className="said">{tail(said)}</p>}
        {reply && <p className="reply">{tail(reply)}</p>}
      </div>
      <div className="talk-row">
        <span className="talk-icon">
          <Icon size={18} aria-hidden />
        </span>
        <div className="talk-text" role="status">
          <strong>{TEXT[phase].title}</strong>
          <span className="muted">{phase === "speaking" && !duplex ? ONE_WAY : TEXT[phase].hint}</span>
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
