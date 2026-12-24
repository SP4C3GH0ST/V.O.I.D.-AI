import type { ProjectPlan, ProjectRunRecord, ProjectSchedule } from "@void/contracts";
import { useCallback, useEffect, useState } from "react";
import type { VoidState } from "../useVoid";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);

/** Schedules, DAG graphs, and run history for durable project workflows. */
export function Workflows({ state }: { state: VoidState }) {
  const [notice, setNotice] = useState<string | null>(null);
  const [plans, setPlans] = useState<ProjectPlan[]>([]);
  const [runs, setRuns] = useState<ProjectRunRecord[]>([]);
  const [schedules, setSchedules] = useState<ProjectSchedule[]>([]);

  const reload = useCallback(async () => {
    const [p, r] = await Promise.all([window.void.listProjects(), window.void.listProjectRuns()]);
    if (p.ok) {
      setPlans(p.value);
      const found = await Promise.all(p.value.map((plan) => window.void.listProjectSchedules(plan.id)));
      setSchedules(found.flatMap((s) => (s.ok ? s.value : [])));
    } else setNotice(p.error);
    if (r.ok) setRuns(r.value);
    else setNotice(r.error);
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEffect(() => {
    return state.subscribe((e) => {
      if (e.type.startsWith("project.")) void reload();
    });
  }, [state, reload]);

  const toggleSchedule = async (scheduleId: string, enabled: boolean) => {
    const r = await window.void.toggleProjectSchedule(scheduleId, enabled);
    if (r.ok) void reload();
    else setNotice(r.error);
  };

  const startRun = async (projectId: string) => {
    const r = await window.void.startProjectRun(projectId);
    if (r.ok) {
      setNotice(null);
      void reload();
    } else setNotice(r.error);
  };

  const cancelRun = async (runId: string) => {
    const r = await window.void.cancelProjectRun(runId);
    if (r.ok) void reload();
    else setNotice(r.error);
  };

  const active = plans.filter((p) => p.status === "active");
  const byProject = new Map(plans.map((p) => [p.id, p]));

  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Workflows</h1>
        <p className="muted">
          Reusable project graphs, weekly schedules, and run history. Create or edit plans on Projects; manage
          schedules and watch runs here.
        </p>
      </header>

      {notice && (
        <div className="notice" role="alert">
          {notice}
          <button type="button" className="ghost small" onClick={() => setNotice(null)}>
            Dismiss
          </button>
        </div>
      )}

      <section className="card">
        <h2>
          Schedules <span className="badge">{schedules.length}</span>
        </h2>
        {schedules.length === 0 ? (
          <p className="muted">
            No weekly schedules yet. Open Projects, activate a plan, then add a weekly schedule.
          </p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Workflow</th>
                <th scope="col">When</th>
                <th scope="col">Next run</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {schedules.map((s) => {
                const plan = byProject.get(s.project_id);
                return (
                  <tr key={s.id}>
                    <td>
                      <strong>{plan?.name ?? s.project_id.slice(0, 8)}</strong>
                      <div className="muted">{plan?.description}</div>
                    </td>
                    <td>
                      {DAYS[s.weekday] ?? s.weekday} {String(s.hour).padStart(2, "0")}:
                      {String(s.minute).padStart(2, "0")} ({s.timezone})
                    </td>
                    <td className="muted">
                      {s.enabled ? new Date(s.next_run_at).toLocaleString() : "Paused"}
                    </td>
                    <td>
                      <label className="check">
                        <input
                          type="checkbox"
                          checked={s.enabled}
                          onChange={(e) => void toggleSchedule(s.id, e.target.checked)}
                        />
                        Enabled
                      </label>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>

      <section className="card">
        <h2>
          Active graphs <span className="badge">{active.length}</span>
        </h2>
        {active.length === 0 ? (
          <p className="muted">No active workflows. Activate a project plan to run its DAG.</p>
        ) : (
          <div className="workflow-grid">
            {active.map((p) => (
              <article key={p.id} className="workflow-card">
                <header>
                  <strong>{p.name}</strong>
                  <span className="muted">v{p.version}</span>
                </header>
                <p className="muted">{p.description}</p>
                <ol className="workflow-dag" aria-label={`Steps for ${p.name}`}>
                  {p.nodes.map((n) => (
                    <li key={n.id}>
                      <span className="run-chip queued">{n.kind}</span> {n.title}
                    </li>
                  ))}
                </ol>
                <div className="file-actions">
                  <button type="button" className="primary small" onClick={() => void startRun(p.id)}>
                    Run now
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="card">
        <h2>
          Run history <span className="badge">{runs.length}</span>
        </h2>
        {runs.length === 0 ? (
          <p className="muted">No workflow runs yet.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Workflow</th>
                <th scope="col">Status</th>
                <th scope="col">Steps</th>
                <th scope="col">Started</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => {
                const plan = byProject.get(r.project_id);
                return (
                  <tr key={r.id}>
                    <td>{plan?.name ?? r.project_id.slice(0, 8)}</td>
                    <td>
                      <span className={`run-chip ${r.status}`}>{r.status}</span>
                    </td>
                    <td>
                      <div style={{ display: "grid", gap: 4 }}>
                        {r.node_states.map((n) => (
                          <div key={n.node_id}>
                            <span className={`run-chip ${n.status}`}>{n.status}</span> {n.title}
                          </div>
                        ))}
                      </div>
                    </td>
                    <td className="muted">
                      {r.started_at ? new Date(r.started_at).toLocaleString() : "—"}
                    </td>
                    <td>
                      {!TERMINAL.has(r.status) ? (
                        <button type="button" className="danger small" onClick={() => void cancelRun(r.id)}>
                          Cancel
                        </button>
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
