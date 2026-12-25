import type { ProjectPlan, ProjectRunRecord, ProjectSchedule } from "@void/contracts";
import { useCallback, useEffect, useState } from "react";
import { ArtifactCard } from "../conversation/Artifact";
import type { VoidState } from "../useVoid";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);

export function Projects({ state }: { state: VoidState }) {
  const [notice, setNotice] = useState<string | null>(null);
  const [plans, setPlans] = useState<ProjectPlan[]>([]);
  const [runs, setRuns] = useState<ProjectRunRecord[]>([]);
  const [schedules, setSchedules] = useState<ProjectSchedule[]>([]);
  const [topic, setTopic] = useState("solar policy");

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

  const createDemo = async () => {
    const r = await window.void.createDemoProject(topic.trim());
    if (r.ok) {
      setNotice(`Created draft project "${r.value.name}". Activate it below to run.`);
      void reload();
    } else {
      setNotice(r.error);
    }
  };

  const lifecycle = async (id: string, action: "activate" | "pause" | "archive") => {
    const r = await window.void.projectLifecycle(id, action);
    if (r.ok) {
      setNotice(null);
      void reload();
    } else {
      setNotice(r.error);
    }
  };

  const startRun = async (projectId: string) => {
    const r = await window.void.startProjectRun(projectId);
    if (r.ok) {
      setNotice(null);
      void reload();
    } else {
      setNotice(r.error);
    }
  };

  const approveNode = async (runId: string, nodeId: string, approve: boolean) => {
    const r = await window.void.approveProjectNode(runId, nodeId, approve);
    if (r.ok) {
      setNotice(null);
      void reload();
    } else {
      setNotice(r.error);
    }
  };

  const cancelRun = async (runId: string) => {
    const r = await window.void.cancelProjectRun(runId);
    if (r.ok) void reload();
    else setNotice(r.error);
  };

  const addWeeklySchedule = async (projectId: string) => {
    const r = await window.void.createProjectSchedule(projectId, {
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
      weekday: 0,
      hour: 9,
      minute: 0,
      enabled: true,
    });
    if (r.ok) {
      setNotice(`Weekly schedule enabled (next run: ${new Date(r.value.next_run_at).toLocaleString()}).`);
      void reload();
    } else {
      setNotice(r.error);
    }
  };

  const toggleSchedule = async (scheduleId: string, enabled: boolean) => {
    const r = await window.void.toggleProjectSchedule(scheduleId, enabled);
    if (r.ok) void reload();
    else setNotice(r.error);
  };

  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Projects</h1>
        <p className="muted">
          Durable background workflows with validated DAGs, checkpoints, worker leases, approval interrupts,
          and an effect ledger that prevents double sends.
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
        <h2>Process factory</h2>
        <p className="muted">
          Create a 5-step cited report project (Research → Review → Owner Approval → Workspace Artifact →
          Notify). It starts as a draft until you activate it.
        </p>
        <div className="hud-form">
          <div className="hud-row">
            <label className="hud-field" htmlFor="project-demo-topic">
              <span className="hud-label">Topic</span>
              <input
                id="project-demo-topic"
                className="hud-input"
                aria-label="Project topic"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="solar policy"
              />
            </label>
            <div className="hud-actions">
              <button
                type="button"
                className="hud-btn"
                onClick={() => void createDemo()}
                disabled={!topic.trim()}
              >
                Create cited report project
              </button>
            </div>
          </div>
        </div>
      </section>

      <section className="card">
        <h2>
          Project plans <span className="badge">{plans.length}</span>
        </h2>
        {plans.length === 0 ? (
          <p className="muted">No project plans yet. Create one above.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Project</th>
                <th scope="col">Status</th>
                <th scope="col">Workflow DAG</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {plans.map((p) => (
                <tr key={p.id}>
                  <td>
                    <strong>
                      {p.name} <span className="muted">v{p.version}</span>
                    </strong>
                    <div className="muted">{p.description}</div>
                    {schedules
                      .filter((s) => s.project_id === p.id)
                      .map((s) => (
                        <label className="check" key={s.id}>
                          <input type="checkbox" checked={s.enabled} onChange={(e) => void toggleSchedule(s.id, e.target.checked)} />
                          Every {DAYS[s.weekday]} at {String(s.hour).padStart(2, "0")}:{String(s.minute).padStart(2, "0")} ({s.timezone})
                          {s.enabled ? `, next ${new Date(s.next_run_at).toLocaleString()}` : ", off"}
                        </label>
                      ))}
                  </td>
                  <td>
                    <span className={`run-chip ${p.status}`}>{p.status}</span>
                  </td>
                  <td className="muted">{p.nodes.map((n) => n.title).join(" → ")}</td>
                  <td>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {p.status === "draft" || p.status === "paused" ? (
                        <button
                          type="button"
                          className="ghost small"
                          aria-label={`Activate ${p.name}`}
                          onClick={() => void lifecycle(p.id, "activate")}
                        >
                          Activate
                        </button>
                      ) : null}
                      {p.status === "active" ? (
                        <>
                          <button
                            type="button"
                            className="primary small"
                            aria-label={`Run ${p.name}`}
                            onClick={() => void startRun(p.id)}
                          >
                            Run now
                          </button>
                          {!schedules.some((s) => s.project_id === p.id) && (
                            <button
                              type="button"
                              className="ghost small"
                              aria-label={`Schedule weekly ${p.name}`}
                              onClick={() => void addWeeklySchedule(p.id)}
                            >
                              Schedule weekly
                            </button>
                          )}
                          <button
                            type="button"
                            className="ghost small"
                            aria-label={`Pause ${p.name}`}
                            onClick={() => void lifecycle(p.id, "pause")}
                          >
                            Pause
                          </button>
                        </>
                      ) : null}
                      {p.status !== "archived" ? (
                        <button
                          type="button"
                          className="ghost small"
                          aria-label={`Archive ${p.name}`}
                          onClick={() => void lifecycle(p.id, "archive")}
                        >
                          Archive
                        </button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="card">
        <h2>
          Project runs <span className="badge">{runs.length}</span>
        </h2>
        {runs.length === 0 ? (
          <p className="muted">No project runs yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="table project-runs">
              <thead>
                <tr>
                  <th scope="col">Run</th>
                  <th scope="col">Status</th>
                  <th scope="col">Checkpoints</th>
                  <th scope="col">Artifacts &amp; Effects</th>
                  <th scope="col">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <code>{r.id.slice(0, 8)}</code>
                      {r.error ? <div className="notice-inline">{r.error}</div> : null}
                    </td>
                    <td>
                      <span className={`run-chip ${r.status}`}>{r.status}</span>
                    </td>
                    <td>
                      <div className="checkpoint-list">
                        {r.node_states.map((n) => (
                          <div key={n.node_id} className="checkpoint-row">
                            <span className={`run-chip ${n.status}`}>{n.status}</span>
                            <span>{n.title}</span>
                            {n.status === "waiting_approval" ? (
                              <span className="stack-row actions">
                                <button
                                  type="button"
                                  className="primary small"
                                  aria-label={`Approve ${n.node_id}`}
                                  onClick={() => void approveNode(r.id, n.node_id, true)}
                                >
                                  Approve
                                </button>
                                <button
                                  type="button"
                                  className="danger small"
                                  aria-label={`Deny ${n.node_id}`}
                                  onClick={() => void approveNode(r.id, n.node_id, false)}
                                >
                                  Deny
                                </button>
                              </span>
                            ) : (
                              <span />
                            )}
                          </div>
                        ))}
                      </div>
                    </td>
                    <td>
                      {(r.artifacts ?? []).length > 0 ? (
                        <div className="artifact-stack">
                          {(r.artifacts ?? []).map((a) => (
                            <ArtifactCard key={a} path={a} name={a.split(/[/\\]/).pop()} expanded />
                          ))}
                        </div>
                      ) : null}
                      {(r.effects ?? []).length > 0 ? (
                        <div className="muted" style={{ marginTop: 6 }}>
                          Effects: {(r.effects ?? []).map((e) => `${e.effect_kind}:${e.status}`).join(", ")}
                        </div>
                      ) : !(r.artifacts ?? []).length ? (
                        <span className="muted">—</span>
                      ) : null}
                    </td>
                    <td>
                      {!TERMINAL.has(r.status) ? (
                        <button
                          type="button"
                          className="ghost small"
                          aria-label={`Cancel project run ${r.id}`}
                          onClick={() => void cancelRun(r.id)}
                        >
                          Cancel
                        </button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
