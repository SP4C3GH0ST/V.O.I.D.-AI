import type { ProjectPlan, ProjectRunRecord, ProjectSchedule } from "@void/contracts";
import { useCallback, useEffect, useState } from "react";
import type { VoidState } from "../useVoid";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);

/** Live workflow status, weekly schedules, and run history. Plans themselves live on Projects. */
export function Workflows({ state }: { state: VoidState }) {
  const [notice, setNotice] = useState<string | null>(null);
  const [plans, setPlans] = useState<ProjectPlan[]>([]);
  const [runs, setRuns] = useState<ProjectRunRecord[]>([]);
  const [schedules, setSchedules] = useState<ProjectSchedule[]>([]);
  const [loaded, setLoaded] = useState(false);

  const reload = useCallback(async () => {
    const [p, r] = await Promise.all([window.void.listProjects(), window.void.listProjectRuns()]);
    if (p.ok) {
      setPlans(p.value);
      const found = await Promise.all(p.value.map((plan) => window.void.listProjectSchedules(plan.id)));
      setSchedules(found.flatMap((s) => (s.ok ? s.value : [])));
    } else setNotice(p.error);
    if (r.ok) setRuns(r.value);
    else setNotice(r.error);
    setLoaded(true);
  }, []);

  useEffect(() => {
    void reload();
    const tick = window.setInterval(() => void reload(), 3000);
    return () => window.clearInterval(tick);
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

  const openPlans = plans.filter((p) => p.status !== "archived");
  const active = openPlans.filter((p) => p.status === "active");
  const waiting = openPlans.filter((p) => p.status === "draft" || p.status === "paused");
  const byProject = new Map(plans.map((p) => [p.id, p]));
  const live = runs.filter((r) => !TERMINAL.has(r.status));

  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Workflows</h1>
        <p className="muted">
          Live status for scheduled and running work. Start ordinary jobs from chat. Run now starts an active
          plan immediately. Status refreshes as steps finish.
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

      {!loaded ? <p className="muted">Loading workflows…</p> : null}

      <section className="card">
        <h2>
          Live now <span className="badge">{live.length}</span>
        </h2>
        {live.length === 0 ? (
          <p className="muted">Nothing is running. Ask in chat, or start an active plan below.</p>
        ) : (
          <div className="run-list">
            {live.map((r) => (
              <article key={r.id} className="run-card">
                <header>
                  <strong>{byProject.get(r.project_id)?.name ?? r.project_id.slice(0, 8)}</strong>
                  <span className={`run-chip ${r.status}`}>{r.status}</span>
                </header>
                <div className="run-steps">
                  {r.node_states.map((n) => (
                    <div key={n.node_id} className="run-step">
                      <span className={`run-chip ${n.status}`}>{n.status}</span>
                      <span>{n.title}</span>
                      <span />
                    </div>
                  ))}
                </div>
                <div className="run-actions">
                  <button type="button" className="danger small" onClick={() => void cancelRun(r.id)}>
                    Cancel
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="card">
        <h2>
          Schedules <span className="badge">{schedules.length}</span>
        </h2>
        {schedules.length === 0 ? (
          <p className="muted">No weekly schedules yet. Create a scheduled project, or activate a plan and add a weekly schedule.</p>
        ) : (
          <div className="plan-list">
            {schedules.map((s) => {
              const plan = byProject.get(s.project_id);
              return (
                <article key={s.id} className="plan-card">
                  <header>
                    <strong>{plan?.name ?? s.project_id.slice(0, 8)}</strong>
                    <span className={`run-chip ${s.enabled ? "active" : "paused"}`}>{s.enabled ? "scheduled" : "paused"}</span>
                  </header>
                  <p className="plan-desc">
                    {DAYS[s.weekday] ?? s.weekday} {String(s.hour).padStart(2, "0")}:{String(s.minute).padStart(2, "0")} ({s.timezone})
                    {s.enabled ? ` · next ${new Date(s.next_run_at).toLocaleString()}` : " · paused"}
                  </p>
                  <div className="plan-actions">
                    <label className="check">
                      <input type="checkbox" checked={s.enabled} onChange={(e) => void toggleSchedule(s.id, e.target.checked)} />
                      Enabled
                    </label>
                    {plan?.status === "active" ? (
                      <button type="button" className="primary small" onClick={() => void startRun(plan.id)}>
                        Run now
                      </button>
                    ) : null}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <section className="card">
        <h2>
          Active graphs <span className="badge">{active.length}</span>
        </h2>
        {active.length === 0 ? (
          <p className="muted">No active workflows. Activate a project plan to run its steps.</p>
        ) : (
          <div className="workflow-grid">
            {active.map((p) => (
              <article key={p.id} className="workflow-card">
                <header>
                  <strong>{p.name}</strong>
                  <span className="muted">v{p.version}</span>
                  <button type="button" className="primary small" onClick={() => void startRun(p.id)}>
                    Run now
                  </button>
                </header>
                <p>{p.description}</p>
                <ol className="workflow-dag" aria-label={`Steps for ${p.name}`}>
                  {p.nodes.map((n) => (
                    <li key={n.id}>
                      <span className="run-chip queued">{n.kind}</span> {n.title}
                    </li>
                  ))}
                </ol>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="card">
        <h2>
          Waiting plans <span className="badge">{waiting.length}</span>
        </h2>
        {waiting.length === 0 ? (
          <p className="muted">No draft or paused plans.</p>
        ) : (
          <div className="plan-list">
            {waiting.map((p) => (
              <article key={p.id} className="plan-card">
                <header>
                  <strong>{p.name}</strong>
                  <span className={`run-chip ${p.status}`}>{p.status}</span>
                </header>
                <p className="plan-desc">{p.description}</p>
                <p className="plan-steps">{p.nodes.map((n) => n.title).join(" → ")}</p>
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
          <div className="run-list">
            {runs.map((r) => {
              const plan = byProject.get(r.project_id);
              return (
                <article key={r.id} className="run-card">
                  <header>
                    <strong>{plan?.name ?? r.project_id.slice(0, 8)}</strong>
                    <span className={`run-chip ${r.status}`}>{r.status}</span>
                    <span className="muted">{r.started_at ? new Date(r.started_at).toLocaleString() : "—"}</span>
                  </header>
                  <div className="run-steps">
                    {r.node_states.map((n) => (
                      <div key={n.node_id} className="run-step">
                        <span className={`run-chip ${n.status}`}>{n.status}</span>
                        <span>{n.title}</span>
                        <span />
                      </div>
                    ))}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
