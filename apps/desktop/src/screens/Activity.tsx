import { useCallback, useEffect, useState } from "react";
import type { AuditRecord, VoidEvent } from "@void/contracts";
import type { VoidState } from "../useVoid";

const MAX_ROWS = 300;
/** Many small updates that say nothing on their own. */
const HIDDEN = new Set(["model.stream.delta", "voice.mouth"]);

/** One line per event. Streamed text chunks are omitted; message text is never shown here. */
export function describe(e: VoidEvent): string | null {
  const p = e.payload as Record<string, unknown>;
  switch (e.type) {
    case "conversation.user_submitted":
      return `Message submitted (${String(p.text ?? "").length} chars, ${String(p.model ?? "")})`;
    case "model.stream.delta":
      return null;
    case "model.stream.completed":
      return `Reply completed (${String(p.text ?? "").length} chars)`;
    case "run.state.changed":
      return `Run ${String(p.status)}${typeof p.error === "string" ? `: ${p.error}` : ""}`;
    case "system.degraded":
      return `Degraded: ${String(p.component ?? "")} ${String(p.detail ?? "")}`.trim();
    case "system.stopped": {
      const n = Array.isArray(p.cancelled_runs) ? p.cancelled_runs.length : 0;
      return `Stop: ${n} run(s) cancelled`;
    }
    default:
      return e.type;
  }
}

export function Activity({ state }: { state: VoidState }) {
  const [tab, setTab] = useState<"events" | "audit">("events");
  const [events, setEvents] = useState<VoidEvent[]>([]);
  const [audit, setAudit] = useState<AuditRecord[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [ev, au] = await Promise.all([window.void.recentEvents(), window.void.audit()]);
    if (ev.ok) setEvents(ev.value.filter((e) => !HIDDEN.has(e.type)).reverse());
    if (au.ok) setAudit(au.value);
    setError(!ev.ok ? ev.error : !au.ok ? au.error : null);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(
    () =>
      state.subscribe((e) => {
        if (HIDDEN.has(e.type)) return;
        setEvents((cur) => (cur.some((x) => x.seq === e.seq) ? cur : [e, ...cur].slice(0, MAX_ROWS)));
      }),
    [state],
  );

  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Activity</h1>
        <p className="muted">The live event log and the audit trail, straight from the API.</p>
      </header>
      <div className="tabs">
        <div className="tabs" role="tablist" aria-label="Activity views">
          {(["events", "audit"] as const).map((t) => (
            <button
              key={t}
              id={`tab-${t}`}
              role="tab"
              aria-selected={tab === t}
              aria-controls="activity-panel"
              className={tab === t ? "tab active" : "tab"}
              onClick={() => setTab(t)}
            >
              {t === "events" ? "Events" : "Audit"}
            </button>
          ))}
        </div>
        <button className="ghost small" onClick={() => void load()}>
          Refresh
        </button>
      </div>
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
      <section className="card" role="tabpanel" id="activity-panel" aria-labelledby={`tab-${tab}`}>
        {tab === "events" ? (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Time</th>
                <th scope="col">Type</th>
                <th scope="col">Run</th>
                <th scope="col">Summary</th>
              </tr>
            </thead>
            <tbody>
              {events.map((e) => (
                <tr key={e.seq}>
                  <td>{e.seq}</td>
                  <td>{new Date(e.timestamp).toLocaleTimeString()}</td>
                  <td>
                    <code>{e.type}</code>
                  </td>
                  <td>
                    <code>{e.run_id?.slice(0, 8) ?? "-"}</code>
                  </td>
                  <td>{describe(e)}</td>
                </tr>
              ))}
              {events.length === 0 && (
                <tr>
                  <td colSpan={5} className="muted">
                    No events yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Time</th>
                <th scope="col">Actor</th>
                <th scope="col">Action</th>
                <th scope="col">Decision</th>
                <th scope="col">Result</th>
                <th scope="col">Summary</th>
              </tr>
            </thead>
            <tbody>
              {audit.map((a, i) => (
                <tr key={a.id ?? i}>
                  <td>{a.timestamp ? new Date(a.timestamp).toLocaleString() : "-"}</td>
                  <td>{a.actor}</td>
                  <td>
                    <code>{a.action}</code>
                  </td>
                  <td className={a.policy_decision === "deny" ? "bad" : undefined}>{a.policy_decision}</td>
                  <td>{a.result}</td>
                  <td>{a.redacted_summary}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
