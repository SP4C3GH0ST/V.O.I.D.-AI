import { useCallback, useEffect, useState } from "react";
import type { AuditRecord, VoidEvent } from "@void/contracts";
import { modelName } from "../models";
import type { VoidState } from "../useVoid";

const MAX_ROWS = 300;
/** Many small updates that say nothing on their own. */
const HIDDEN = new Set(["model.stream.delta", "voice.mouth"]);

/** One line per event. Streamed text chunks are omitted; message text is never shown here. */
export function describe(e: VoidEvent): string | null {
  const p = e.payload as Record<string, unknown>;
  switch (e.type) {
    case "conversation.user_submitted":
      return `Message submitted (${String(p.text ?? "").length} chars, ${modelName(String(p.model ?? ""))})`;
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
    default: {
      const words = e.type.replace(/[._]/g, " ");
      return words.charAt(0).toUpperCase() + words.slice(1);
    }
  }
}

export function Activity({ state }: { state: VoidState }) {
  const [tab, setTab] = useState<"events" | "audit" | "windows">("events");
  const [events, setEvents] = useState<VoidEvent[]>([]);
  const [audit, setAudit] = useState<AuditRecord[]>([]);
  const [windows, setWindows] = useState<{ title?: string; process?: string }[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [ev, au] = await Promise.all([window.void.recentEvents(), window.void.audit()]);
    if (ev.ok) setEvents(ev.value.filter((e) => !HIDDEN.has(e.type)).reverse());
    if (au.ok) setAudit(au.value);
    setError(!ev.ok ? ev.error : !au.ok ? au.error : null);
  }, []);

  const loadWindows = useCallback(async () => {
    const r = await window.void.executeTool({ tool: "windows.list_windows", args: {} });
    if (!r.ok) {
      setError(r.error);
      setWindows([]);
      return;
    }
    const list = (r.value.detail.windows as { title?: string; process?: string }[] | undefined) ?? [];
    setWindows(list);
    setError(r.value.verified ? null : r.value.summary);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (tab === "windows") void loadWindows();
  }, [tab, loadWindows]);

  useEffect(
    () =>
      state.subscribe((e) => {
        if (HIDDEN.has(e.type)) return;
        setEvents((cur) => (cur.some((x) => x.seq === e.seq) ? cur : [e, ...cur].slice(0, MAX_ROWS)));
      }),
    [state.subscribe],
  );

  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Activity</h1>
        <p className="muted">The live event log, the audit trail, and a read-only list of open windows. Chat can list windows too.</p>
        <div className="db-tabs">
          <div className="tab-group" role="tablist" aria-label="Activity views">
          {(["events", "audit", "windows"] as const).map((t) => (
            <button
              key={t}
              id={`tab-${t}`}
              role="tab"
              aria-selected={tab === t}
              aria-controls="activity-panel"
              className={`db-tab ${tab === t ? "active" : ""}`}
              onClick={() => setTab(t)}
            >
              {t === "events" ? "Events" : t === "audit" ? "Audit" : "Open windows"}
            </button>
          ))}
          </div>
          <button
            className="ghost small"
            onClick={() => {
              void load();
              if (tab === "windows") void loadWindows();
            }}
          >
            Refresh
          </button>
        </div>
      </header>
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
      <section className="card" role="tabpanel" id="activity-panel" aria-labelledby={`tab-${tab}`}>
        {tab === "windows" ? (
          windows === null ? (
            <p className="muted">Reading open windows.</p>
          ) : windows.length === 0 ? (
            <p className="muted">No windows listed.</p>
          ) : (
            <ul className="window-list">
              {windows.map((w, i) => (
                <li key={`${w.process ?? "app"}-${i}`}>
                  {w.title || "Untitled"} <span className="muted">({w.process || "unknown process"})</span>
                </li>
              ))}
            </ul>
          )
        ) : tab === "events" ? (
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
                  <td className="when">{new Date(e.timestamp).toLocaleTimeString()}</td>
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
                  <td className="when">{a.timestamp ? new Date(a.timestamp).toLocaleString() : "-"}</td>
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
