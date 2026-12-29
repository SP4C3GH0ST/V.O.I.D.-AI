import { useCallback, useEffect, useState } from "react";
import type { Approval } from "@void/contracts";
import type { VoidState } from "../useVoid";

/** Exact-bound action approvals: previews, decisions, expiry and revocation (spec 8.1, T17). */
export function Approvals({ state }: { state: VoidState }) {
  const [items, setItems] = useState<Approval[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const r = await window.void.listApprovals();
    if (r.ok) setItems(r.value);
    else setError(r.error);
  }, []);

  useEffect(() => {
    void load();
    return state.subscribe((e) => {
      if (e.type.startsWith("approval.") || e.type.startsWith("tool.")) void load();
    });
  }, [load, state.subscribe]);

  const act = async (fn: () => Promise<{ ok: boolean; error?: string }>) => {
    const r = await fn();
    if (!r.ok) setError(r.error ?? "failed");
    else setError(null);
    void load();
  };

  const pending = items.filter((a) => a.status === "pending" && a.id);

  const approveAll = async () => {
    for (const a of pending) {
      const r = await window.void.decideApproval(a.id as string, true);
      if (!r.ok) {
        setError(r.error);
        void load();
        return;
      }
    }
    setError(null);
    void load();
  };

  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Approvals</h1>
        <p className="muted">
          Every write action is bound to the exact preview you saw — tool, version and arguments. Change anything and
          the approval is invalidated. Approvals expire after five minutes and can be spent only once.
        </p>
      </header>
      <section className="card">
        {pending.length > 0 && (
          <div className="plan-actions">
            <button type="button" className="primary small" onClick={() => void approveAll()}>
              Approve all ({pending.length})
            </button>
          </div>
        )}
        {items.length === 0 ? (
          <p className="muted">No approvals yet. Previews from the Tools screen appear here. Pending writes also show in chat.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Action</th>
                <th scope="col">Risk</th>
                <th scope="col">Status</th>
                <th scope="col">Expires</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((a) => (
                <tr key={a.id}>
                  <td>
                    <div>{a.preview}</div>
                    <div className="muted">
                      <code>{a.tool}</code> v{a.tool_version} · hash <code>{a.args_hash.slice(0, 8)}…</code>
                    </div>
                  </td>
                  <td>
                    <span className="run-chip">{a.risk}</span>
                  </td>
                  <td>
                    <span className={`run-chip ${a.status === "approved" ? "running" : ""}`}>{a.status}</span>
                  </td>
                  <td>{new Date(a.expires_at).toLocaleTimeString()}</td>
                  <td>
                    {a.status === "pending" && a.id && (
                      <span className="row-actions">
                        <button type="button" className="ghost small" onClick={() => void act(() => window.void.decideApproval(a.id as string, true))}>
                          Approve
                        </button>
                        <button type="button" className="ghost small" onClick={() => void act(() => window.void.decideApproval(a.id as string, false))}>
                          Deny
                        </button>
                      </span>
                    )}
                    {a.status === "approved" && a.id && (
                      <button type="button" className="ghost small" onClick={() => void act(() => window.void.revokeApproval(a.id as string))}>
                        Revoke
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {error && (
          <p className="notice-inline" role="alert">
            {error}
          </p>
        )}
      </section>
    </div>
  );
}
