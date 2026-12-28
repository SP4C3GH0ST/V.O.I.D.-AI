import { Check, Loader, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import type { ToolStep } from "../chat";
import { OpenButton } from "./Artifact";

export { OpenButton };

function discreet(summary: string, label: string): string {
  const s = summary.trim();
  if (/^Clicked\s*\(\s*\d+/i.test(s) || /^Clicked the control/i.test(s)) return "Clicked a control";
  if (/^Screen\s+\d+/i.test(s) || /^Looked at the screen/i.test(s)) return "Looked at the screen";
  if (/^Need permission/i.test(s)) return s;
  return s || label;
}

/** Live worker log in the message. File artifacts also render inline below (Claude-style). */
export function ToolSteps({ steps, active }: { steps: readonly ToolStep[]; active: boolean }) {
  const sources = new Map(steps.flatMap((s) => s.sources.map((x) => [x.url, x.title] as const)));
  const shots = steps.filter((s) => s.file && s.image);
  const files = (() => {
    const seen = new Set<string>();
    return steps.filter((s) => {
      if (!s.file || s.image || s.state !== "ok") return false;
      if (seen.has(s.file.path)) return false;
      seen.add(s.file.path);
      return true;
    });
  })();
  return (
    <div className="steps">
      <p className="steps-label muted">Worker log</p>
      <ul className="step-list" aria-label="Worker log">
        {steps.map((s) => {
          const running = s.state === "running" && active;
          return (
            <li key={s.id} className={running ? "step running" : `step ${s.state === "ok" ? "ok" : "failed"}`}>
              {running ? <Loader size={14} aria-hidden /> : s.state === "ok" ? <Check size={14} aria-hidden /> : <TriangleAlert size={14} aria-hidden />}
              <span>{running ? `${s.label}\u2026` : s.state === "running" ? `${s.label}: stopped` : discreet(s.summary, s.label)}</span>
            </li>
          );
        })}
      </ul>
      {!active && files.length > 0 && (
        <p className="artifact-chip muted">
          {files.length === 1 ? files[0]?.file?.name : `${files.length} files`} in Artifacts
        </p>
      )}
      {shots.map((s) => (
        <Shot key={s.id} step={s} />
      ))}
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
