import { useCallback, useEffect, useState } from "react";
import type { Approval } from "@void/contracts";
import { grantPermission } from "./ChatPermissions";

const ALWAYS_KEY = "void.chat.always-allow-tools.v1";

function loadAlways(): Set<string> {
  try {
    const raw = JSON.parse(localStorage.getItem(ALWAYS_KEY) ?? "[]") as unknown;
    return new Set(Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

function saveAlways(tools: Set<string>) {
  localStorage.setItem(ALWAYS_KEY, JSON.stringify([...tools]));
}

/** Pending write approvals appear in chat — Approve, Deny, or Always allow this tool. */
export function ChatApprovals({
  subscribe,
}: {
  subscribe: (fn: (e: { type: string }) => void) => () => void;
}) {
  const [items, setItems] = useState<Approval[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [always, setAlways] = useState(loadAlways);

  const load = useCallback(async () => {
    const r = await window.void.listApprovals();
    if (!r.ok) {
      setError(r.error);
      return;
    }
    setError(null);
    const pending = r.value.filter((a) => a.status === "pending" && a.id);
    const remembered = loadAlways();
    setAlways(remembered);
    // Auto-approve tools the owner marked Always allow (still exact-bound per request).
    for (const a of pending) {
      if (a.id && remembered.has(a.tool)) {
        await window.void.decideApproval(a.id, true);
      }
    }
    const again = await window.void.listApprovals();
    if (again.ok) setItems(again.value.filter((a) => a.status === "pending" && a.id));
    else setItems(pending.filter((a) => !remembered.has(a.tool)));
  }, []);

  useEffect(() => {
    void load();
    return subscribe((e) => {
      if (e.type.startsWith("approval.") || e.type.startsWith("tool.")) void load();
    });
  }, [load, subscribe]);

  const act = async (id: string, approve: boolean, rememberTool?: string) => {
    const r = await window.void.decideApproval(id, approve);
    if (!r.ok) {
      setError(r.error);
      return;
    }
    if (approve && rememberTool) {
      const next = new Set(loadAlways());
      next.add(rememberTool);
      saveAlways(next);
      setAlways(next);
      grantPermission("allowSystemAccess");
    }
    void load();
  };

  if (items.length === 0 && !error) return null;

  return (
    <div className="chat-approvals" role="region" aria-label="Approvals needed">
      <header className="chat-approvals-head">
        <strong>Approval needed</strong>
        <span className="muted">{items.length || "—"}</span>
      </header>
      {items.map((a) => (
        <article key={a.id} className="chat-approval-card">
          <p className="chat-approval-preview">{a.preview}</p>
          <p className="muted chat-approval-meta">
            <code>{a.tool}</code> · {a.risk} · expires {new Date(a.expires_at).toLocaleTimeString()}
          </p>
          <div className="chat-approval-actions">
            <button type="button" className="primary small" onClick={() => void act(a.id as string, true)}>
              Allow
            </button>
            <button
              type="button"
              className="ghost small"
              title="Allow this and always allow this tool type from chat"
              onClick={() => void act(a.id as string, true, a.tool)}
            >
              Always allow
            </button>
            <button type="button" className="ghost small" onClick={() => void act(a.id as string, false)}>
              Deny
            </button>
          </div>
          {always.has(a.tool) && <p className="muted chat-approval-meta">Remembered for {a.tool}</p>}
        </article>
      ))}
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
