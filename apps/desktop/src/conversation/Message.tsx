import type { VoidEvent } from "@void/contracts";
import { ChevronDown, Paperclip, Pencil, RefreshCw, ShieldCheck, Volume2 } from "lucide-react";
import { memo, useContext, useEffect, useState } from "react";
import { openIn, PaneContext } from "../artifacts";
import type { ChatMessage, ToolStep } from "../chat";
import { CopyButton } from "./CopyButton";
import { FileChip } from "./FileChip";
import { Markdown } from "./Markdown";
import { modeLabel } from "./modes";
import { hostOf, Trail } from "./Steps";
import { TaskCard } from "./TaskCard";
import { splitAttachments } from "./trail";
import { useSmoothText } from "./useSmoothText";

interface Props {
  message: ChatMessage;
  /** Set on the newest finished reply only. */
  onAgain?: (() => void) | undefined;
  onReuse: (text: string) => void;
  /** Speak this reply aloud with local speech. */
  onSpeak?: ((text: string) => void) | undefined;
  /** Set on the newest finished reply only: answer its question with one press. */
  onAnswer?: ((text: string) => void) | undefined;
  subscribe: (fn: (e: VoidEvent) => void) => () => void;
  onOpenTasks: () => void;
}

export const MessageView = memo(
  function MessageView({ message: m, onAgain, onReuse, onSpeak, onAnswer, subscribe, onOpenTasks }: Props) {
    if (m.role === "system") {
      return (
        <article className="message system">
          <div className="bubble">{m.text}</div>
        </article>
      );
    }
    if (m.role === "user") return <UserMessage message={m} onReuse={onReuse} />;
    const active = m.status === "queued" || m.status === "running" || m.status === "streaming";
    const seconds = m.startedAt && m.endedAt ? (m.endedAt - m.startedAt) / 1000 : null;
    const meta = [modeLabel(m.model, m.reasoning, m.deep, m.make?.kind), seconds === null ? null : `${seconds.toFixed(1)} s`].filter(Boolean);
    return (
      <article className={`message assistant ${active ? "streaming" : ""}`} aria-label="V.O.I.D.">
        <span className="avatar" aria-hidden />
        <div className="reply">
          <div className="bubble">
            <Trail message={m} active={active} />
            <Pictures steps={m.steps} />
            <Answer text={m.text} active={active} />
            {(m.status === "failed" || m.status === "cancelled") && (
              <div className={`run-status ${m.status}`}>
                {m.status === "failed" ? `Failed: ${m.error ?? "unknown error"}` : "Stopped"}
              </div>
            )}
            {!active && <Files steps={m.steps} />}
            {!active && <Sources steps={m.steps} />}
            {m.task && <TaskCard task={m.task} subscribe={subscribe} onOpenTasks={onOpenTasks} />}
            {onAnswer && <Answers message={m} onAnswer={onAnswer} />}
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
    a.message.stage === b.message.stage &&
    a.message.task?.projectId === b.message.task?.projectId &&
    a.message.options?.join("\n") === b.message.options?.join("\n") &&
    a.message.permission?.again === b.message.permission?.again &&
    trailKey(a.message) === trailKey(b.message) &&
    a.onAgain === b.onAgain &&
    a.onReuse === b.onReuse &&
    a.onSpeak === b.onSpeak &&
    a.onAnswer === b.onAnswer &&
    a.subscribe === b.subscribe &&
    a.onOpenTasks === b.onOpenTasks,
);

const trailKey = (m: ChatMessage) =>
  m.trail
    ?.map((t) =>
      t.kind === "step"
        ? `${t.key}:${t.step.state}:${t.step.file?.path ?? ""}:${t.step.summary}`
        : t.kind === "thought"
          ? `${t.key}:${t.text.length}:${t.seconds}`
          : t.key,
    )
    .join() ?? "";

/** The words of the reply, typed out at an even pace while they arrive. */
function Answer({ text, active }: { text: string; active: boolean }) {
  const { shown, typing } = useSmoothText(text, active);
  if (!shown) return null;
  return <Markdown text={shown} live={active || typing} />;
}

const LONG_CHARS = 900;
const LONG_LINES = 14;

function UserMessage({ message: m, onReuse }: { message: ChatMessage; onReuse: (text: string) => void }) {
  const [all, setAll] = useState(false);
  const { said, files } = splitAttachments(m.text);
  const long = said.length > LONG_CHARS || said.split("\n").length > LONG_LINES;
  return (
    <article className="message user" aria-label="You">
      {files.length > 0 && (
        <ul className="sent-files" aria-label="Attached files">
          {files.map((name) => (
            <li key={name}>
              <Paperclip size={12} aria-hidden /> {name}
            </li>
          ))}
        </ul>
      )}
      {said && <div className={long && !all ? "bubble long" : "bubble"}>{said}</div>}
      <div className="message-tools">
        {long && (
          <button type="button" className="ghost small" aria-expanded={all} onClick={() => setAll(!all)}>
            {all ? "Show less" : "Show all"}
          </button>
        )}
        <CopyButton text={() => m.text} label="Copy message" />
        <button type="button" className="icon-btn" aria-label="Edit and send again" title="Edit and send again" onClick={() => onReuse(m.text)}>
          <Pencil size={15} aria-hidden />
        </button>
      </div>
    </article>
  );
}

/** One press answers what V.O.I.D. just asked, or allows the app it needs and repeats the request. */
function Answers({ message: m, onAnswer }: { message: ChatMessage; onAnswer: (text: string) => void }) {
  const [error, setError] = useState<string | null>(null);
  const permission = m.permission;
  if (!permission && !m.options?.length) return null;
  const allow = async () => {
    if (!permission) return;
    const r = await window.void.grantAccess(permission.app, true);
    if (r.ok) onAnswer(permission.again);
    else setError(r.error);
  };
  return (
    <div className="answers" role="group" aria-label="Quick answers">
      {permission && (
        <button type="button" className="answer allow" onClick={() => void allow()}>
          <ShieldCheck size={14} aria-hidden /> Allow {permission.app}
        </button>
      )}
      {m.options?.map((option) => (
        <button key={option} type="button" className="answer" onClick={() => onAnswer(option)}>
          {option}
        </button>
      ))}
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

function Files({ steps }: { steps: readonly ToolStep[] | undefined }) {
  const files = new Map<string, NonNullable<ToolStep["file"]>>();
  for (const s of steps ?? []) if (s.file && !s.image && !s.video && s.state === "ok") files.set(s.file.path, s.file);
  if (files.size === 0) return null;
  return (
    <div className="file-chips">
      {[...files.values()].map((f) => (
        <FileChip key={f.path} path={f.path} name={f.name} location={f.location} />
      ))}
    </div>
  );
}

function Sources({ steps }: { steps: readonly ToolStep[] | undefined }) {
  const sources = new Map((steps ?? []).flatMap((s) => s.sources.map((x) => [x.url, x.title] as const)));
  if (sources.size === 0) return null;
  return (
    <details className="sources">
      <summary>
        <ChevronDown size={13} aria-hidden />
        {sources.size} source{sources.size === 1 ? "" : "s"}
      </summary>
      <ol>
        {[...sources].map(([url, title]) => (
          <li key={url}>
            <a href={url} target="_blank" rel="noreferrer">
              {title}
            </a>{" "}
            <span className="muted">{hostOf(url)}</span>
          </li>
        ))}
      </ol>
    </details>
  );
}

/** A file that came as text, as something a player can jump about in. */
function objectUrl(dataUrl: string): string {
  const comma = dataUrl.indexOf(",");
  const bytes = Uint8Array.from(atob(dataUrl.slice(comma + 1)), (c) => c.charCodeAt(0));
  return URL.createObjectURL(new Blob([bytes], { type: /^data:([^;]+)/.exec(dataUrl)?.[1] ?? "video/mp4" }));
}

function Pictures({ steps }: { steps: readonly ToolStep[] | undefined }) {
  const shots = (steps ?? []).filter((s) => s.file && (s.image || s.video));
  return shots.map((s) => (s.video ? <Film key={s.id} step={s} /> : <Shot key={s.id} step={s} />));
}

/** A video with its own player. It starts only when the owner presses play, because it has sound. */
function Film({ step }: { step: ToolStep }) {
  const path = step.file?.path ?? "";
  const [src, setSrc] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let current = true;
    let made: string | null = null;
    void window.void.workspaceVideo(path).then((r) => {
      if (!current) return;
      if (!r.ok) {
        setError(r.error);
        return;
      }
      made = objectUrl(r.value.data_url);
      setSrc(made);
    });
    return () => {
      current = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [path]);
  const name = step.file?.name ?? "Video";
  return (
    <figure className="shot made film">
      {src && <video src={src} controls loop playsInline preload="auto" aria-label={step.output || name} />}
      {error && <p className="muted">Video unavailable: {error}</p>}
      <figcaption>
        <FileChip path={path} name={name} location={step.file?.location ?? path} />
      </figcaption>
    </figure>
  );
}

function Shot({ step }: { step: ToolStep }) {
  const path = step.file?.path ?? "";
  const pane = useContext(PaneContext);
  const [src, setSrc] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let current = true;
    void window.void.workspaceImage(path).then((r) => {
      if (!current) return;
      if (r.ok) setSrc(r.value.data_url);
      else setError(r.error);
    });
    return () => {
      current = false;
    };
  }, [path]);
  const name = step.file?.name ?? "Screenshot";
  return (
    <figure className={step.picture ? "shot made" : "shot"}>
      {src && (
        <button type="button" className="shot-view" aria-label={`Show ${name} large`} title="Show it large" onClick={() => openIn(pane, path)}>
          <img src={src} alt={step.picture ? step.output || name : `Screenshot ${name}`} />
        </button>
      )}
      {error && <p className="muted">Picture unavailable: {error}</p>}
      <figcaption>
        <FileChip path={path} name={name} location={step.file?.location ?? path} />
      </figcaption>
    </figure>
  );
}
