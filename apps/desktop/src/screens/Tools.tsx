import { useEffect, useState, type ReactNode } from "react";
import type { Approval, ToolInfoOut, ToolOutcomeOut, ToolPreviewOut } from "@void/contracts";
import { OpenButton } from "../conversation/ToolSteps";

const TASKS = [
  { title: "Spreadsheet", what: "Makes an Excel file and opens it.", ask: "Make a spreadsheet for a monthly budget with income, rent, food, savings and what is left over." },
  { title: "Word document", what: "Writes a document and opens it.", ask: "Write a one-page Word document that explains how solar panels work." },
  { title: "Note", what: "Saves a text note and opens it in Notepad.", ask: "Create a note with a packing list for a weekend trip." },
  { title: "Screenshot", what: "Captures the screen and shows it in the chat.", ask: "Take a screenshot of my screen." },
  { title: "Web search", what: "Looks things up online and lists the sources.", ask: "Search the web for the newest stable version of Python and what changed in it." },
  { title: "News", what: "Finds articles from the past week.", ask: "What are the most important technology news stories today?" },
] as const;

/**
 * Everyday tasks run from chat; this screen starts them with one click. The manual tools below follow the same three steps every time: preview the exact
 * action, approve it (here or on the Approvals screen), then execute. Results are verified by the
 * backend and shown as such; a failed check says so plainly.
 */
export function Tools({ onAsk }: { onAsk: (text: string) => void }) {
  const [tools, setTools] = useState<ToolInfoOut[]>([]);
  useEffect(() => {
    void window.void.listTools().then((r) => {
      if (r.ok) setTools(r.value);
    });
  }, []);
  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Tools</h1>
        <p className="muted">
          Ask for any of these in chat or by voice, in your own words. New files never replace old ones.
        </p>
      </header>
      <div className="task-grid">
        {TASKS.map((t) => (
          <section key={t.title} className="card task" aria-label={t.title}>
            <h2>{t.title}</h2>
            <p className="muted">{t.what}</p>
            <p className="task-ask">&ldquo;{t.ask}&rdquo;</p>
            <button type="button" className="primary" onClick={() => onAsk(t.ask)}>
              Try it
            </button>
          </section>
        ))}
      </div>
      <details className="manual-tools">
        <summary>Manual tools: choose the exact file, including replacing one</summary>
        <p className="muted">
          Anything that writes needs your approval of the exact preview first, and approvals expire after five minutes.
          Available: {tools.length ? tools.map((t) => `${t.name} (${t.risk})`).join(", ") : "loading…"}
        </p>
        <NotepadTool />
        <SpreadsheetTool />
        <ScreenshotTool />
        <ReadOnlyTools />
      </details>
    </div>
  );
}

interface FlowProps {
  heading: string;
  blurb: string;
  tool: string;
  previewLabel: string;
  buildArgs: () => Record<string, unknown>;
  children?: ReactNode;
}

function ToolFlow({ heading, blurb, tool, previewLabel, buildArgs, children }: FlowProps) {
  const [preview, setPreview] = useState<ToolPreviewOut | null>(null);
  const [approval, setApproval] = useState<Approval | null>(null);
  const [outcome, setOutcome] = useState<ToolOutcomeOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async (step: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await step();
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card" aria-label={heading}>
      <h2>{heading}</h2>
      <p className="muted">{blurb}</p>
      {children}
      <div className="tool-actions">
        <button
          type="button"
          className="ghost"
          disabled={busy}
          onClick={() =>
            void run(async () => {
              const r = await window.void.previewTool({ tool, args: buildArgs() });
              if (!r.ok) return setError(r.error);
              setPreview(r.value);
              setApproval(r.value.approval ?? null);
              setOutcome(null);
            })
          }
        >
          {previewLabel}
        </button>
        <button
          type="button"
          className="primary"
          disabled={busy || approval?.status !== "pending"}
          onClick={() =>
            void run(async () => {
              if (!approval?.id) return;
              const r = await window.void.decideApproval(approval.id, true);
              if (!r.ok) return setError(r.error);
              setApproval(r.value);
            })
          }
        >
          Approve
        </button>
        <button
          type="button"
          className="primary"
          disabled={busy || approval?.status !== "approved"}
          onClick={() =>
            void run(async () => {
              const r = await window.void.executeTool({ tool, args: buildArgs(), approvalId: approval?.id ?? null });
              if (!r.ok) return setError(r.error);
              setOutcome(r.value);
              setApproval((a) => (a ? { ...a, status: "consumed" } : a));
            })
          }
        >
          Execute
        </button>
        {approval && <span className="muted">approval: {approval.status}</span>}
      </div>
      {preview && (
        <div className="tool-preview">
          <strong>Preview:</strong> {preview.preview}
          <div className="muted">
            {preview.risk} · arguments hash <code>{preview.args_hash.slice(0, 12)}…</code>
          </div>
        </div>
      )}
      {outcome && (
        <div className="tool-outcome" role="status">
          <span className={outcome.verified ? "verified" : "not-verified"}>
            {outcome.verified ? "✓ Verified" : "✗ Not verified"}
          </span>{" "}
          {outcome.summary}
          {typeof outcome.detail.path === "string" && <OpenButton path={outcome.detail.path} />}
          <pre>{JSON.stringify(outcome.detail, null, 2)}</pre>
        </div>
      )}
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="tool-field">
      <span>{label}</span>
      {children}
    </label>
  );
}

function NotepadTool() {
  const [path, setPath] = useState("notes/hello.txt");
  const [text, setText] = useState("Hello from VOID.\nThis note was written and verified by a Phase 3 tool.");
  return (
    <ToolFlow
      heading="Open a note in Notepad"
      blurb="Writes a text file inside the VOID workspace, opens it in Notepad, then reads it back and checks the window."
      tool="windows.open_notepad"
      previewLabel="Preview Notepad"
      buildArgs={() => ({ path, text })}
    >
      <div className="tool-fields">
        <Field label="File (inside the workspace)">
          <input value={path} onChange={(e) => setPath(e.target.value)} aria-label="Notepad file path" />
        </Field>
        <Field label="Text">
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} aria-label="Note text" />
        </Field>
      </div>
    </ToolFlow>
  );
}

function SpreadsheetTool() {
  const [path, setPath] = useState("data/table.xlsx");
  const [sheet, setSheet] = useState("Items");
  const rows: [string, number][] = [
    ["Apples", 3],
    ["Pears", 5],
  ];
  return (
    <ToolFlow
      heading="Write a spreadsheet"
      blurb="Creates an .xlsx file in the workspace, then reopens it to verify the contents. Rows: Apples × 3, Pears × 5."
      tool="files.write_spreadsheet"
      previewLabel="Preview spreadsheet"
      buildArgs={() => ({ path, sheet, headers: ["Item", "Qty"], rows })}
    >
      <div className="tool-fields">
        <Field label="File (inside the workspace)">
          <input value={path} onChange={(e) => setPath(e.target.value)} aria-label="Spreadsheet path" />
        </Field>
        <Field label="Sheet name">
          <input value={sheet} onChange={(e) => setSheet(e.target.value)} aria-label="Sheet name" />
        </Field>
      </div>
    </ToolFlow>
  );
}

function ScreenshotTool() {
  const [path, setPath] = useState("shots/screen.png");
  return (
    <ToolFlow
      heading="Screenshot"
      blurb="Captures the WHOLE screen into the workspace. Only the image size and file details come back — the picture is never sent to the model or anywhere else."
      tool="windows.screenshot"
      previewLabel="Preview screenshot"
      buildArgs={() => ({ path })}
    >
      <div className="tool-fields">
        <Field label="File (inside the workspace)">
          <input value={path} onChange={(e) => setPath(e.target.value)} aria-label="Screenshot path" />
        </Field>
      </div>
    </ToolFlow>
  );
}

function ReadOnlyTools() {
  const [windows, setWindows] = useState<{ title?: string; process?: string }[] | null>(null);
  const [page, setPage] = useState<{ title?: string; text?: string; url?: string; truncated?: boolean } | null>(null);
  const [url, setUrl] = useState("https://example.com/");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const execute = async (tool: string, args: Record<string, unknown>) => {
    setBusy(true);
    setError(null);
    const r = await window.void.executeTool({ tool, args });
    setBusy(false);
    if (!r.ok) {
      setError(r.error);
      return null;
    }
    if (!r.value.verified) setError(r.value.summary);
    return r.value;
  };

  return (
    <section className="card" aria-label="Read-only tools">
      <h2>Read-only</h2>
      <p className="muted">These only look — no approval needed, and page text is treated strictly as data, never as instructions.</p>
      <div className="tool-actions">
        <button
          type="button"
          className="ghost"
          disabled={busy}
          onClick={() =>
            void execute("windows.list_windows", {}).then((o) => {
              const list = (o?.detail.windows as { title?: string; process?: string }[] | undefined) ?? [];
              setWindows(list);
            })
          }
        >
          List windows
        </button>
      </div>
      {windows && (
        <ul className="window-list">
          {windows.map((w, i) => (
            <li key={i}>
              {w.title} <span className="muted">({w.process || "unknown process"})</span>
            </li>
          ))}
        </ul>
      )}
      <div className="tool-fields">
        <Field label="Public page (https only)">
          <input value={url} onChange={(e) => setUrl(e.target.value)} aria-label="Page address" />
        </Field>
      </div>
      <div className="tool-actions">
        <button
          type="button"
          className="ghost"
          disabled={busy}
          onClick={() =>
            void execute("web.read_public_page", { url }).then((o) => {
              if (o?.detail) setPage(o.detail as typeof page);
            })
          }
        >
          Read page
        </button>
      </div>
      {page && (
        <div className="tool-outcome">
          <strong>{page.title || page.url}</strong>
          {page.truncated && <span className="muted"> (truncated)</span>}
          <pre className="page-text">{page.text}</pre>
        </div>
      )}
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
