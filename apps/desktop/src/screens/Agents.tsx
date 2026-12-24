import { useState } from "react";
import { satelliteColor } from "../core/visual";
import type { VoidState } from "../useVoid";
import { Unavailable } from "./Unavailable";

export function Agents({ state }: { state: VoidState }) {
  const [notice, setNotice] = useState<string | null>(null);
  const runs = state.core.runs;
  const cancel = async (id: string) => {
    const r = await window.void.cancelRun(id);
    setNotice(r.ok ? null : r.error);
  };
  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Agents</h1>
        <p className="muted">Each active run appears here and as a light orbiting the brain.</p>
      </header>
      <section className="card">
        <h2>Active runs ({runs.length})</h2>
        {runs.length === 0 ? (
          <p className="muted">Nothing is running.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Run</th>
                <th scope="col">Status</th>
                <th scope="col">Since</th>
                <th scope="col">Conversation</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id}>
                  <td>
                    <span className="sat" style={{ background: satelliteColor(r.id) }} aria-hidden />
                    <code>{r.id}</code>
                  </td>
                  <td>
                    <span className={`run-chip ${r.status}`}>{r.status}</span>
                  </td>
                  <td>{new Date(r.since).toLocaleTimeString()}</td>
                  <td>
                    <code>{r.conversationId?.slice(0, 8) ?? "-"}</code>
                  </td>
                  <td>
                    <button className="ghost small" onClick={() => void cancel(r.id)}>
                      Cancel
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {notice && (
          <p className="notice-inline" role="alert">
            {notice}
          </p>
        )}
      </section>
      <Unavailable
        title="Agent Factory"
        phase="Phase 5"
        summary="Create, version and permission specialised agents; VOID starts worker runs itself (ADR-001)."
      />
    </div>
  );
}
