import { Check, FileSpreadsheet, FileText, Loader, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import type { ToolStep } from "../chat";

/** What V.O.I.D. did for this reply: live progress, the files it made, screenshots and web sources. */
export function ToolSteps({ steps, active }: { steps: readonly ToolStep[]; active: boolean }) {
  const sources = new Map(steps.flatMap((s) => s.sources.map((x) => [x.url, x.title] as const)));
  return (
    <div className="steps">
      <ul className="step-list" aria-label="Steps">
        {steps.map((s) => {
          const running = s.state === "running" && active;
          return (
            <li key={s.id} className={running ? "step running" : `step ${s.state === "ok" ? "ok" : "failed"}`}>
              {running ? <Loader size={14} aria-hidden /> : s.state === "ok" ? <Check size={14} aria-hidden /> : <TriangleAlert size={14} aria-hidden />}
              <span>{running ? `${s.label}\u2026` : s.state === "running" ? `${s.label}: stopped` : s.summary}</span>
            </li>
          );
        })}
      </ul>
      {steps.map((s) => s.file && (s.image ? <Shot key={s.id} step={s} /> : <FileCard key={s.id} step={s} />))}
      {sources.size > 0 && !active && (
        <details className="sources">
          <summary>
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
      )}
    </div>
  );
}

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

export function OpenButton({ path }: { path: string }) {
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <>
      <button
        type="button"
        className="ghost small"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          setNote(null);
          void window.void.openFile(path).then((r) => {
            setBusy(false);
            setNote(r.ok ? (r.value.opened ? null : "No window was seen") : r.error);
          });
        }}
      >
        {busy ? "Opening\u2026" : "Open"}
      </button>
      {note && (
        <span className="muted" role="alert">
          {note}
        </span>
      )}
    </>
  );
}

function FileCard({ step }: { step: ToolStep }) {
  const file = step.file;
  if (!file) return null;
  const Icon = file.name.endsWith(".xlsx") ? FileSpreadsheet : FileText;
  return (
    <div className="file-card">
      <Icon size={22} aria-hidden />
      <div className="file-text">
        <strong>{file.name}</strong>
        <span className="muted" title={file.location}>
          {file.location}
        </span>
      </div>
      <OpenButton path={file.path} />
    </div>
  );
}

function Shot({ step }: { step: ToolStep }) {
  const path = step.file?.path ?? "";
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
  return (
    <figure className="shot">
      {src && <img src={src} alt={`Screenshot ${step.file?.name ?? ""}`} />}
      {error && <p className="muted">Picture unavailable: {error}</p>}
      <figcaption>
        <span className="muted" title={step.file?.location}>
          {step.file?.location}
        </span>
        <OpenButton path={path} />
      </figcaption>
    </figure>
  );
}
