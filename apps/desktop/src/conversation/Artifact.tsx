import type { FilePreviewOut } from "@void/contracts";
import { FileSpreadsheet, FileText, FolderOpen, X } from "lucide-react";
import { useEffect, useState } from "react";
import { grantPermission, useChatPermissions } from "./ChatPermissions";

export function OpenButton({ path }: { path: string }) {
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const perms = useChatPermissions();

  const open = () => {
    setBusy(true);
    setNote(null);
    void window.void.openFile(path).then((r) => {
      setBusy(false);
      setNote(r.ok ? (r.value.opened ? null : "No window was seen") : r.error);
    });
  };

  return (
    <>
      <button type="button" className="ghost small" disabled={busy} onClick={open}>
        {busy ? "Opening\u2026" : "Open"}
      </button>
      {!perms.autoOpenFiles && /\.(xlsx|docx)$/i.test(path) && (
        <button
          type="button"
          className="ghost small"
          disabled={busy}
          title="Open Office files automatically next time"
          onClick={() => {
            grantPermission("autoOpenFiles");
            open();
          }}
        >
          Allow &amp; remember
        </button>
      )}
      {note && (
        <span className="muted" role="alert">
          {note}
        </span>
      )}
    </>
  );
}

/** One workspace file: full drive path, open, show in Explorer, and an in-app preview when possible. */
export function ArtifactCard({
  path,
  location,
  name,
  expanded = false,
  onExpand,
}: {
  path: string;
  location?: string;
  name?: string;
  /** When true, load an inline preview under the card (opt-in; never auto-opens the file). */
  expanded?: boolean;
  /** Lets a page own the preview, so it stays open when this card moves between lists. */
  onExpand?: (path: string) => void;
}) {
  const label = name || path.split(/[/\\]/).pop() || path;
  const [preview, setPreview] = useState(false);
  const [inline, setInline] = useState<FilePreviewOut | null>(null);
  const [copied, setCopied] = useState(false);
  const perms = useChatPermissions();
  const where = inline?.location || location || path;
  const downloadHref = where ? `file:///${where.replace(/\\/g, "/")}` : "";
  const Icon = label.endsWith(".xlsx") ? FileSpreadsheet : FileText;
  const wantPreview = expanded && perms.allowPreviews;

  const copyDownload = () => {
    const text = downloadHref || where;
    void window.void.copyText(text).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    });
  };

  useEffect(() => {
    if (!wantPreview) {
      setInline(null);
      return;
    }
    let current = true;
    void window.void.previewFile(path).then((r) => {
      if (current && r.ok) setInline(r.value);
    });
    return () => {
      current = false;
    };
  }, [path, wantPreview]);

  return (
    <>
      <div className="file-card artifact-card">
        <Icon size={22} aria-hidden />
        <div className="file-text">
          <strong>{label}</strong>
          <button
            type="button"
            className="file-path"
            title={`Copy full path: ${where}`}
            onClick={() => {
              void window.void.copyText(where);
            }}
          >
            {where}
          </button>
        </div>
        <div className="file-actions">
          <button type="button" className="ghost small" onClick={() => (onExpand ? onExpand(path) : setPreview(true))}>
            Expand
          </button>
          <OpenButton path={path} />
          <RevealButton path={path} />
          <button
            type="button"
            className="ghost small"
            title={downloadHref || where}
            onClick={copyDownload}
          >
            {copied ? "Copied" : "Download link"}
          </button>
        </div>
        {downloadHref && (
          <p className="file-download muted" title="Local downloadable path — Open or Folder to get the file">
            <span className="sr-only">Download link: </span>
            <code className="file-path">{downloadHref}</code>
          </p>
        )}
      </div>
      {preview && <ArtifactPreview path={path} onClose={() => setPreview(false)} />}
    </>
  );
}

function RevealButton({ path }: { path: string }) {
  const [note, setNote] = useState<string | null>(null);
  return (
    <button
      type="button"
      className="ghost small"
      title="Show in File Explorer"
      onClick={() => {
        setNote(null);
        void window.void.revealFile(path).then((r) => {
          if (!r.ok) setNote(r.error);
        });
      }}
    >
      <FolderOpen size={14} aria-hidden />
      {note ? note : "Folder"}
    </button>
  );
}

/** Live render inside the Artifacts stage — HTML runs in a sandbox, docs stay formatted. */
export function ArtifactView({
  path,
  name,
  onOpenCode,
}: {
  path: string;
  name?: string;
  onOpenCode?: (path: string) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [body, setBody] = useState<FilePreviewOut | null>(null);
  const label = name || path.split(/[/\\]/).pop() || path;
  const isHtml = /\.html?$/i.test(label);

  useEffect(() => {
    let current = true;
    void window.void.previewFile(path).then((r) => {
      if (!current) return;
      if (r.ok) setBody(r.value);
      else setError(r.error);
    });
    return () => {
      current = false;
    };
  }, [path]);

  return (
    <div className="artifact-stage" data-testid="artifact-stage">
      <header className="artifact-head">
        <div>
          <h2>{body?.name ?? label}</h2>
        </div>
        <div className="file-actions">
          {onOpenCode && (
            <button type="button" className="ghost small" onClick={() => onOpenCode(path)}>
              Open in Code
            </button>
          )}
          <OpenButton path={path} />
          <RevealButton path={path} />
        </div>
      </header>
      <div className="artifact-body">
        {error && <p className="muted">{error}</p>}
        {!error && !body && <p className="muted">Loading…</p>}
        {isHtml && body?.text && (
          <iframe
            title={label}
            sandbox="allow-scripts"
            src={`void-artifact://preview/?path=${encodeURIComponent(path)}`}
          />
        )}
        {body?.kind === "image" && body.data_url && <img src={body.data_url} alt={body.name} />}
        {!isHtml && body?.text && /\.(md|docx|pptx|xlsx|csv)$/i.test(label) && (
          <div className="artifact-doc">
            {body.text.split(/\n{2,}/).map((block, i) =>
              block.startsWith("## ") || block.startsWith("Slide ") ? (
                <h2 key={i}>{block.replace(/^##\s*/, "")}</h2>
              ) : (
                <p key={i}>{block}</p>
              ),
            )}
          </div>
        )}
        {!isHtml && body?.text && !/\.(md|docx|pptx|xlsx|csv)$/i.test(label) && (
          <pre className="artifact-text">{body.text}</pre>
        )}
        {body && !body.text && body.kind !== "image" && !isHtml && (
          <p className="muted">Preview is not available for this type. Open it or show it in your folder.</p>
        )}
      </div>
    </div>
  );
}

export function ArtifactPreview({ path, onClose }: { path: string; onClose: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [body, setBody] = useState<FilePreviewOut | null>(null);

  useEffect(() => {
    let current = true;
    void window.void.previewFile(path).then((r) => {
      if (!current) return;
      if (r.ok) setBody(r.value);
      else setError(r.error);
    });
    return () => {
      current = false;
    };
  }, [path]);

  return (
    <div className="artifact-modal" role="dialog" aria-modal="true" aria-label="Artifact preview">
      <div className="artifact-panel">
        <header className="artifact-head">
          <div>
            <h2>{body?.name ?? "Preview"}</h2>
            {body && (
              <button
                type="button"
                className="file-path"
                title="Copy full path"
                onClick={() => void window.void.copyText(body.location)}
              >
                {body.location}
              </button>
            )}
          </div>
          <div className="file-actions">
            <OpenButton path={path} />
            <RevealButton path={path} />
            <button type="button" className="ghost small" aria-label="Close preview" onClick={onClose}>
              <X size={16} />
            </button>
          </div>
        </header>
        <div className="artifact-body">
          {error && <p className="muted">{error}</p>}
          {!error && !body && <p className="muted">Loading…</p>}
          {body?.kind === "image" && body.data_url && <img src={body.data_url} alt={body.name} />}
          {/\.html?$/i.test(path) && body?.text && (
            <iframe
              title={body.name}
              sandbox="allow-scripts"
              src={`void-artifact://preview/?path=${encodeURIComponent(path)}`}
            />
          )}
          {!/\.html?$/i.test(path) &&
            (body?.kind === "text" || body?.kind === "table" || body?.kind === "office") &&
            body.text != null && <pre className="artifact-text">{body.text}</pre>}
          {body && !body.text && body.kind !== "image" && (
            <p className="muted">Preview is not available for this type. Open it or show it in your folder.</p>
          )}
        </div>
      </div>
      <button type="button" className="artifact-backdrop" aria-label="Close" onClick={onClose} />
    </div>
  );
}
