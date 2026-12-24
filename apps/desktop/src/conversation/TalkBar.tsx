import { AudioLines, Cog, Mic } from "lucide-react";
import type { TalkPhase } from "./useTalk";

const TEXT: Record<Exclude<TalkPhase, "off">, { title: string; hint: string }> = {
  listening: { title: "Listening", hint: "The microphone is on. Just talk, then pause." },
  working: { title: "Working on it", hint: "The microphone is off." },
  speaking: { title: "Speaking", hint: "The microphone is off. Interrupt to talk." },
};

export function TalkBar({ phase, onInterrupt, onEnd }: { phase: TalkPhase; onInterrupt: () => void; onEnd: () => void }) {
  if (phase === "off") return null;
  const Icon = phase === "listening" ? Mic : phase === "working" ? Cog : AudioLines;
  return (
    <div className={`talk-bar ${phase}`} role="status" data-testid="talk-bar" data-phase={phase}>
      <span className="talk-icon">
        <Icon size={18} aria-hidden />
      </span>
      <div className="talk-text">
        <strong>{TEXT[phase].title}</strong>
        <span className="muted">{TEXT[phase].hint}</span>
      </div>
      {phase === "speaking" && (
        <button type="button" className="ghost small" onClick={onInterrupt}>
          Interrupt
        </button>
      )}
      <button type="button" className="ghost small" onClick={onEnd}>
        End
      </button>
    </div>
  );
}
