import { Pencil, RefreshCw, Volume2 } from "lucide-react";
import { memo, useEffect, useState } from "react";
import type { ChatMessage } from "../chat";
import { CopyButton } from "./CopyButton";
import { Markdown } from "./Markdown";
import { modeLabel } from "./modes";
import { ToolSteps } from "./ToolSteps";

interface Props {
  message: ChatMessage;
  /** Set on the newest finished reply only. */
  onAgain?: (() => void) | undefined;
  onReuse: (text: string) => void;
  /** Speak this reply aloud with local speech. */
  onSpeak?: ((text: string) => void) | undefined;
}

export const MessageView = memo(
  function MessageView({ message: m, onAgain, onReuse, onSpeak }: Props) {
    if (m.role === "system") {
      return (
        <article className="message system">
          <div className="bubble">{m.text}</div>
        </article>
      );
    }
    if (m.role === "user") {
      return (
        <article className="message user" aria-label="You">
          <div className="bubble">{m.text}</div>
          <div className="message-tools">
            <CopyButton text={() => m.text} label="Copy message" />
            <button type="button" className="icon-btn" aria-label="Edit and send again" title="Edit and send again" onClick={() => onReuse(m.text)}>
              <Pencil size={15} aria-hidden />
            </button>
          </div>
        </article>
      );
    }
    const active = m.status === "queued" || m.status === "running" || m.status === "streaming";
    const seconds = m.startedAt && m.endedAt ? (m.endedAt - m.startedAt) / 1000 : null;
    const meta = [modeLabel(m.model, m.reasoning, m.deep), seconds === null ? null : `${seconds.toFixed(1)} s`].filter(Boolean);
    return (
      <article className={`message assistant ${m.status === "streaming" ? "streaming" : ""}`} aria-label="V.O.I.D.">
        <span className="avatar" aria-hidden />
        <div className="reply">
          <div className="bubble">
            {m.steps && <ToolSteps steps={m.steps} active={active} />}
            {active && !m.text ? <Waiting message={m} /> : <Markdown text={m.text} />}
            {(m.status === "failed" || m.status === "cancelled") && (
              <div className={`run-status ${m.status}`}>
                {m.status === "failed" ? `Failed: ${m.error ?? "unknown error"}` : "Stopped"}
              </div>
            )}
          </div>
          {!active && (
            <div className="message-tools">
              {m.text && <CopyButton text={() => m.text} label="Copy reply" />}
              {onSpeak && m.text && (
                <button type="button" className="icon-btn" aria-label="Listen to this reply" title="Listen (local speech)" onClick={() => onSpeak(m.text)}>
                  <Volume2 size={15} aria-hidden />
                </button>
              )}
              {onAgain && (
                <button type="button" className="icon-btn" aria-label="Ask again for a different answer" title="Ask again for a different answer" onClick={onAgain}>
                  <RefreshCw size={15} aria-hidden />
                </button>
              )}
              <span className="message-meta">{meta.join(" · ")}</span>
            </div>
          )}
        </div>
      </article>
    );
  },
  // Folding events rebuilds every message object, so compare what is shown. Callbacks are stable by design.
  (a, b) =>
    a.message.text === b.message.text &&
    a.message.status === b.message.status &&
    a.message.error === b.message.error &&
    a.message.endedAt === b.message.endedAt &&
    stepsKey(a.message) === stepsKey(b.message) &&
    a.onAgain === b.onAgain &&
    a.onReuse === b.onReuse &&
    a.onSpeak === b.onSpeak,
);

const stepsKey = (m: ChatMessage) =>
  m.steps?.map((s) => `${s.id}:${s.state}:${s.file?.path ?? ""}:${s.summary}`).join() ?? "";

const SLOW_S = 15;

function Waiting({ message: m }: { message: ChatMessage }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const seconds = Math.max(0, Math.floor((now - (m.startedAt ?? now)) / 1000));
  const label = m.status === "queued" ? "Queued" : m.reasoning ? "Thinking" : "Waiting for the model";
  return (
    <div className="typing">
      <span className="dots" aria-hidden>
        <i />
        <i />
        <i />
      </span>
      {label}
      {seconds > 0 && <span aria-hidden> · {seconds} s</span>}
      {seconds >= SLOW_S && (
        <span className="slow-hint">After a break or a change of model, loading it can take over a minute.</span>
      )}
    </div>
  );
}
