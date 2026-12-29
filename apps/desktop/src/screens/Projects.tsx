import type { ProjectPlan, ProjectRunRecord, ProjectSchedule } from "@void/contracts";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArtifactCard, ArtifactPreview } from "../conversation/Artifact";
import type { VoidState } from "../useVoid";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);
const LIVE = new Set(["queued", "running", "waiting_approval"]);

type Depth = "brief" | "medium" | "deep" | "full" | "thesis";
type SaveKind = "note" | "docx" | "sheet" | "ppt" | "artifact";

const DEPTHS: { id: Depth; label: string; hint: string }[] = [
  { id: "brief", label: "Brief", hint: "Shortest pass, lighter model" },
  { id: "medium", label: "Medium", hint: "Balanced research" },
  { id: "deep", label: "Deep", hint: "Longer pass, stronger model" },
  { id: "full", label: "Full report", hint: "Full cited report" },
  { id: "thesis", label: "Thesis", hint: "Longest pass, strongest model" },
];

const SAVE_FOR: Record<Depth, SaveKind[]> = {
  brief: ["note", "docx"],
  medium: ["note", "docx", "sheet"],
  deep: ["note", "docx", "sheet", "ppt"],
  full: ["artifact", "note", "docx", "sheet", "ppt"],
  thesis: ["artifact", "note", "docx", "sheet", "ppt"],
};

const SAVE_LABEL: Record<SaveKind, string> = {
  note: "Notepad",
  docx: "Save as DOCX",
  sheet: "Spreadsheet",
  ppt: "PPT",
  artifact: "Artifact",
};

function defaultSaves(depth: Depth): SaveKind[] {
  return depth === "full" || depth === "thesis" ? ["artifact"] : ["note", "docx"];
}

export function Projects({ state }: { state: VoidState }) {
  const [notice, setNotice] = useState<string | null>(null);
  const [plans, setPlans] = useState<ProjectPlan[]>([]);
  const [runs, setRuns] = useState<ProjectRunRecord[]>([]);
  const [schedules, setSchedules] = useState<ProjectSchedule[]>([]);
  const [topic, setTopic] = useState("solar policy");
  const [projectName, setProjectName] = useState("");
  const [guidelines, setGuidelines] = useState("");
  const [online, setOnline] = useState(true);
  const [depth, setDepth] = useState<Depth>("full");
  const [saves, setSaves] = useState<SaveKind[]>(["artifact"]);
  const [scheduleOn, setScheduleOn] = useState(false);
  const [days, setDays] = useState<number[]>([0]);
  const [hour, setHour] = useState(9);
  const [minute, setMinute] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const [previewPath, setPreviewPath] = useState<string | null>(null);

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

  const availableSaves = SAVE_FOR[depth];

  const pickDepth = (next: Depth) => {
    if (!online && next === "thesis") return;
    setDepth(next);
    setSaves((cur) => {
      const allowed = SAVE_FOR[next];
      const kept = cur.filter((s) => allowed.includes(s));
      return kept.length ? kept : defaultSaves(next);
    });
  };

  const pickOnline = (next: boolean) => {
    setOnline(next);
    if (!next && depth === "thesis") pickDepth("full");
  };

  const toggleSave = (kind: SaveKind) => {
    if (!availableSaves.includes(kind)) return;
    setSaves((cur) => (cur.includes(kind) ? cur.filter((s) => s !== kind) : [...cur, kind]));
  };

  const toggleDay = (day: number) => {
    setDays((cur) => (cur.includes(day) ? cur.filter((d) => d !== day) : [...cur, day].sort((a, b) => a - b)));
  };

  const createTask = async (runNow: boolean) => {
    if (!topic.trim()) return;
    if (saves.length === 0) {
      setNotice("Pick at least one save option.");
      return;
    }
    if (scheduleOn && days.length === 0) {
      setNotice("Pick at least one schedule day.");
      return;
    }
    const r = await window.void.createDemoProject({
      topic: topic.trim(),
      guidelines: guidelines.trim(),
      name: projectName.trim() || undefined,
      online,
      depth,
      saves,
    });
    if (!r.ok) {
      setNotice(r.error);
      return;
    }
    let plan = r.value;
    const on = await window.void.projectLifecycle(plan.id, "activate");
    if (!on.ok) {
      setNotice(`Created "${plan.name}", but activate failed: ${on.error}`);
      void reload();
      return;
    }
    plan = on.value;
    if (scheduleOn) {
      const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
      for (const weekday of days) {
        const scheduled = await window.void.createProjectSchedule(plan.id, {
          timezone,
          weekday,
          hour,
          minute,
          enabled: true,
        });
        if (!scheduled.ok) {
          setNotice(`Activated "${plan.name}", but a schedule failed: ${scheduled.error}`);
          void reload();
          return;
        }
      }
    }
    if (runNow) {
      const started = await window.void.startProjectRun(plan.id);
      if (!started.ok) {
        setNotice(`Activated "${plan.name}", but the run did not start: ${started.error}`);
        void reload();
        return;
      }
      setNotice(`Activated "${plan.name}" and started it.`);
    } else if (scheduleOn) {
      const names = days.map((d) => DAYS[d]).join(", ");
      setNotice(`Activated "${plan.name}" and scheduled ${names} at ${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}.`);
    } else {
      setNotice(`Activated "${plan.name}".`);
    }
    setOpenId(plan.id);
    void reload();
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

  const byProject = new Map(plans.map((p) => [p.id, p]));
  const latestRun = new Map<string, ProjectRunRecord>();
  for (const run of runs) {
    const prev = latestRun.get(run.project_id);
    if (!prev || (run.started_at ?? run.id) > (prev.started_at ?? prev.id)) latestRun.set(run.project_id, run);
  }
  const planned = plans.filter((p) => p.status !== "archived");
  const live = runs.filter((r) => LIVE.has(r.status));
  const saveHint = useMemo(() => availableSaves.map((s) => SAVE_LABEL[s]).join(", "), [availableSaves]);

  return (
    <div className="screen tasks-screen">
      <header className="screen-head">
        <h1>Tasks</h1>
        <p className="muted">Research, schedule, save, and run from one list. Approving continues the same run.</p>
      </header>

      {notice && (
        <div className="notice" role="alert">
          {notice}
          <button type="button" className="ghost small" onClick={() => setNotice(null)}>
            Dismiss
          </button>
        </div>
      )}

      <section className="card task-create">
        <h2>New Task</h2>
        <div className="hud-form project-create">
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
            <label className="hud-field" htmlFor="project-demo-name">
              <span className="hud-label">Name, optional</span>
              <input
                id="project-demo-name"
                className="hud-input"
                aria-label="Project name"
                value={projectName}
                onChange={(e) => setProjectName(e.target.value)}
                placeholder="Leave blank to name it from the topic"
              />
            </label>
          </div>
          <label className="hud-field" htmlFor="project-demo-guide">
            <span className="hud-label">What to cover</span>
            <textarea
              id="project-demo-guide"
              className="hud-textarea"
              aria-label="Project guidelines"
              rows={3}
              value={guidelines}
              onChange={(e) => setGuidelines(e.target.value)}
              placeholder="Questions to answer, who it is for, and anything to leave out."
            />
          </label>

          <div className="task-choice">
            <span className="hud-label">Research</span>
            <div className="task-choice-row" role="group" aria-label="Research mode">
              <button type="button" className={online ? "task-pick on" : "task-pick"} aria-pressed={online} onClick={() => pickOnline(true)}>
                Online research
              </button>
              <button type="button" className={!online ? "task-pick on" : "task-pick"} aria-pressed={!online} onClick={() => pickOnline(false)}>
                Offline
              </button>
            </div>
          </div>

          <div className="task-choice">
            <span className="hud-label">Depth</span>
            <div className="task-choice-row" role="radiogroup" aria-label="Research depth">
              {DEPTHS.map((item) => {
                const blocked = !online && item.id === "thesis";
                return (
                  <button
                    key={item.id}
                    type="button"
                    role="radio"
                    className={depth === item.id ? "task-pick on" : "task-pick"}
                    aria-checked={depth === item.id}
                    disabled={blocked}
                    title={blocked ? "Thesis needs online research" : item.hint}
                    onClick={() => pickDepth(item.id)}
                  >
                    {item.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="task-choice">
            <span className="hud-label">Weekly schedule</span>
            <div className="task-choice-row">
              <button
                type="button"
                className={scheduleOn ? "task-pick on" : "task-pick"}
                aria-pressed={scheduleOn}
                onClick={() => setScheduleOn((v) => !v)}
              >
                {scheduleOn ? "Schedule on" : "Schedule off"}
              </button>
            </div>
          </div>
          {scheduleOn ? (
            <div className="task-schedule">
              <div className="task-choice">
                <span className="hud-label">Days</span>
                <div className="task-choice-row" role="group" aria-label="Schedule days">
                  <button
                    type="button"
                    className={days.length === 7 ? "task-pick on" : "task-pick"}
                    aria-pressed={days.length === 7}
                    onClick={() => setDays(days.length === 7 ? [] : [0, 1, 2, 3, 4, 5, 6])}
                  >
                    All days
                  </button>
                  {DAYS.map((day, i) => (
                    <button
                      key={day}
                      type="button"
                      className={days.includes(i) ? "task-pick on" : "task-pick"}
                      aria-pressed={days.includes(i)}
                      onClick={() => toggleDay(i)}
                    >
                      {day.slice(0, 3)}
                    </button>
                  ))}
                </div>
              </div>
              <div className="hud-row">
                <label className="hud-field task-hour" htmlFor="project-demo-hour">
                  <span className="hud-label">Hour</span>
                  <select id="project-demo-hour" className="hud-select" aria-label="Schedule hour" value={hour} onChange={(e) => setHour(Number(e.target.value))}>
                    {Array.from({ length: 24 }, (_, i) => (
                      <option key={i} value={i}>
                        {String(i).padStart(2, "0")}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="hud-field task-hour" htmlFor="project-demo-minute">
                  <span className="hud-label">Minute</span>
                  <select
                    id="project-demo-minute"
                    className="hud-select"
                    aria-label="Schedule minute"
                    value={minute}
                    onChange={(e) => setMinute(Number(e.target.value))}
                  >
                    {[0, 15, 30, 45].map((m) => (
                      <option key={m} value={m}>
                        {String(m).padStart(2, "0")}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </div>
          ) : null}

          <div className="task-choice">
            <span className="hud-label">Save</span>
            <p className="muted task-save-hint">Available at this depth: {saveHint}.</p>
            <div className="task-choice-row" role="group" aria-label="Save options">
              {availableSaves.map((kind) => (
                <button
                  key={kind}
                  type="button"
                  className={saves.includes(kind) ? "task-pick on" : "task-pick"}
                  aria-pressed={saves.includes(kind)}
                  onClick={() => toggleSave(kind)}
                >
                  {SAVE_LABEL[kind]}
                </button>
              ))}
            </div>
          </div>

          <div className="hud-actions">
            <button type="button" className="hud-btn" aria-label="Activate" onClick={() => void createTask(false)} disabled={!topic.trim()}>
              Activate
            </button>
            <button
              type="button"
              className="hud-btn"
              aria-label="Activate and run"
              onClick={() => void createTask(true)}
              disabled={!topic.trim()}
            >
              Activate and run
            </button>
          </div>
        </div>
      </section>

      <section className="card">
        <h2>
          Live now <span className="badge">{live.length}</span>
        </h2>
        {live.length === 0 ? (
          <p className="muted">Nothing is running.</p>
        ) : (
          <div className="run-list">
            {live.map((r) => (
              <RunCard
                key={r.id}
                run={r}
                name={byProject.get(r.project_id)?.name ?? r.id.slice(0, 8)}
                onApprove={approveNode}
                onCancel={cancelRun}
                onExpand={setPreviewPath}
              />
            ))}
          </div>
        )}
      </section>

      <section className="card">
        <h2>
          Tasks <span className="badge">{planned.length}</span>
        </h2>
        {!loaded ? (
          <p className="muted">Loading tasks…</p>
        ) : planned.length === 0 ? (
          <p className="muted">No open tasks. Create one above, or ask in chat.</p>
        ) : (
          <div className="plan-list task-list">
            {planned.map((p) => {
              const last = latestRun.get(p.id);
              const busy = last != null && LIVE.has(last.status);
              const open = openId === p.id;
              const mine = schedules.filter((s) => s.project_id === p.id);
              return (
                <article key={p.id} className={`plan-card task-card ${open ? "open" : ""}`}>
                  <header>
                    <button type="button" className="task-open" onClick={() => setOpenId(open ? null : p.id)}>
                      <strong>
                        {p.name} <span className="muted">v{p.version}</span>
                      </strong>
                    </button>
                    <span className={`run-chip ${p.status}`}>{p.status}</span>
                    {last ? <span className={`run-chip ${last.status}`}>{last.status}</span> : null}
                    <div className="plan-actions">
                      {p.status === "draft" || p.status === "paused" ? (
                        <button type="button" className="ghost small" aria-label={`Activate ${p.name}`} onClick={() => void lifecycle(p.id, "activate")}>
                          Activate
                        </button>
                      ) : null}
                      {p.status === "active" ? (
                        <>
                          <button type="button" className="primary small" aria-label={`Run ${p.name}`} disabled={busy} onClick={() => void startRun(p.id)}>
                            {busy ? "Running" : "Run now"}
                          </button>
                          {mine.length === 0 && (
                            <button type="button" className="ghost small" aria-label={`Schedule weekly ${p.name}`} onClick={() => void addWeeklySchedule(p.id)}>
                              Schedule weekly
                            </button>
                          )}
                          <button type="button" className="ghost small" aria-label={`Pause ${p.name}`} onClick={() => void lifecycle(p.id, "pause")}>
                            Pause
                          </button>
                        </>
                      ) : null}
                      {p.status !== "archived" ? (
                        <button type="button" className="ghost small" aria-label={`Archive ${p.name}`} onClick={() => void lifecycle(p.id, "archive")}>
                          Archive
                        </button>
                      ) : null}
                      <button type="button" className="ghost small" onClick={() => setOpenId(open ? null : p.id)}>
                        {open ? "Hide details" : "Details"}
                      </button>
                    </div>
                  </header>
                  <p className="plan-desc">{p.description}</p>
                  {mine.map((s) => (
                    <label className="check" key={s.id}>
                      <input
                        type="checkbox"
                        checked={s.enabled}
                        aria-label={`Every ${DAYS[s.weekday]} at ${String(s.hour).padStart(2, "0")}:${String(s.minute).padStart(2, "0")}`}
                        onChange={(e) => void toggleSchedule(s.id, e.target.checked)}
                      />
                      Every {DAYS[s.weekday]} at {String(s.hour).padStart(2, "0")}:{String(s.minute).padStart(2, "0")} ({s.timezone})
                      {s.enabled ? `, next ${new Date(s.next_run_at).toLocaleString()}` : ", off"}
                    </label>
                  ))}
                  {open ? (
                    <>
                      <ol className="task-steps">
                        {p.nodes.map((n) => (
                          <li key={n.id}>{n.title}</li>
                        ))}
                      </ol>
                      {last && !LIVE.has(last.status) ? (
                        <RunCard run={last} name={p.name} onApprove={approveNode} onCancel={cancelRun} onExpand={setPreviewPath} />
                      ) : null}
                    </>
                  ) : null}
                </article>
              );
            })}
          </div>
        )}
      </section>
      {previewPath ? <ArtifactPreview key={previewPath} path={previewPath} onClose={() => setPreviewPath(null)} /> : null}
    </div>
  );
}

function RunCard({
  run,
  name,
  onApprove,
  onCancel,
  onExpand,
}: {
  run: ProjectRunRecord;
  name: string;
  onApprove: (runId: string, nodeId: string, approve: boolean) => Promise<void>;
  onCancel: (runId: string) => Promise<void>;
  onExpand: (path: string) => void;
}) {
  return (
    <article className="run-card">
      <header>
        <strong>{name}</strong>
        <code>{run.id.slice(0, 8)}</code>
        <span className={`run-chip ${run.status}`}>{run.status}</span>
      </header>
      {run.error ? <div className="notice-inline">{run.error}</div> : null}
      <div className="run-steps">
        {run.node_states.map((n) => (
          <div key={n.node_id} className="run-step">
            <span className={`run-chip ${n.status}`}>{n.status}</span>
            <span>{n.title}</span>
            {n.status === "waiting_approval" ? (
              <span className="run-actions">
                <button type="button" className="primary small" aria-label={`Approve ${n.node_id}`} onClick={() => void onApprove(run.id, n.node_id, true)}>
                  Approve
                </button>
                <button type="button" className="danger small" aria-label={`Deny ${n.node_id}`} onClick={() => void onApprove(run.id, n.node_id, false)}>
                  Deny
                </button>
              </span>
            ) : (
              <span />
            )}
          </div>
        ))}
      </div>
      {(run.artifacts ?? []).length > 0 ? (
        <>
          <p className="muted">Artifacts: {(run.artifacts ?? []).join(", ")}</p>
          <div className="artifact-stack">
            {(run.artifacts ?? []).map((a) => (
              <ArtifactCard key={a} path={a} name={a.split(/[/\\]/).pop()} expanded onExpand={onExpand} />
            ))}
          </div>
        </>
      ) : null}
      {(run.effects ?? []).length > 0 ? (
        <p className="muted">Effects: {(run.effects ?? []).map((e) => `${e.effect_kind}:${e.status}`).join(", ")}</p>
      ) : null}
      {!TERMINAL.has(run.status) ? (
        <div className="run-actions">
          <button type="button" className="ghost small" aria-label={`Cancel project run ${run.id}`} onClick={() => void onCancel(run.id)}>
            Cancel
          </button>
        </div>
      ) : null}
    </article>
  );
}
