import type { ProjectPlan, ProjectRunRecord, ProjectSchedule } from "@void/contracts";
import { Archive, CalendarClock, Check, ChevronDown, ListChecks, LoaderCircle, Pause, Play, RotateCw, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArtifactCard, ArtifactPreview } from "../conversation/Artifact";
import { inOrder, stepLine, TaskSteps, whenText, WORDS } from "../conversation/TaskCard";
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
  const [said, setSaid] = useState<string | null>(null);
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
  const [doing, setDoing] = useState<Record<string, Record<string, string>>>({});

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
      const step = stepLine(e);
      if (step) setDoing((d) => ({ ...d, [step.run]: { ...d[step.run], [step.node]: step.line } }));
      else if (e.type.startsWith("project.") && e.type !== "project.step") void reload();
    });
  }, [state.subscribe, reload]);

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
      setSaid(`“${plan.name}” is running.`);
    } else if (scheduleOn) {
      const names = days.map((d) => DAYS[d]).join(", ");
      setSaid(`“${plan.name}” will run every ${names} at ${clock({ hour, minute })}.`);
    } else {
      setSaid(`“${plan.name}” is ready.`);
    }
    setNotice(null);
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
      setSaid(`It runs every week from now on. Next: ${whenText(r.value.next_run_at)}.`);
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
    if (!prev || run.created_at > prev.created_at) latestRun.set(run.project_id, run);
  }
  const nextRun = (id: string) =>
    schedules
      .filter((s) => s.project_id === id && s.enabled)
      .map((s) => s.next_run_at)
      .sort()[0];
  const shown = plans.filter((p) => p.status !== "archived");
  // A task that ran and is not on a schedule is done. It can run again, but it does not wait for anything.
  const finished = shown.filter((p) => {
    const last = latestRun.get(p.id);
    return p.status === "active" && last !== undefined && !LIVE.has(last.status) && !nextRun(p.id);
  });
  const planned = shown
    .filter((p) => !finished.includes(p))
    .sort((a, b) => (nextRun(a.id) ?? "~").localeCompare(nextRun(b.id) ?? "~"));
  const live = runs.filter((r) => LIVE.has(r.status));
  const saveHint = useMemo(() => availableSaves.map((s) => SAVE_LABEL[s]).join(", "), [availableSaves]);

  const card = (p: ProjectPlan) => (
    <TaskRow
      key={p.id}
      plan={p}
      last={latestRun.get(p.id)}
      next={nextRun(p.id)}
      schedules={schedules.filter((s) => s.project_id === p.id)}
      open={openId === p.id}
      onOpen={(open) => setOpenId(open ? p.id : null)}
      onRun={startRun}
      onLifecycle={lifecycle}
      onWeekly={addWeeklySchedule}
      onToggle={toggleSchedule}
      onApprove={approveNode}
      onCancel={cancelRun}
      onExpand={setPreviewPath}
    />
  );

  return (
    <div className="screen tasks-screen">
      <header className="screen-head">
        <h1>Tasks</h1>
        <p className="muted">
          Set up research here, or say “schedule a task” in chat or by voice. What you start yourself runs through to the end;
          what you schedule runs at its time.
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

      {!notice && said && (
        <div className="notice said" role="status">
          {said}
          <button type="button" className="ghost small" onClick={() => setSaid(null)}>
            Dismiss
          </button>
        </div>
      )}

      <div className="tasks-columns">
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

      <div className="tasks-list">
        {live.length > 0 && (
          <section className="card" aria-label="Live now">
            <h2>
              Live now <span className="badge">{live.length}</span>
            </h2>
            {live.map((r) => (
              <RunCard
                key={r.id}
                run={r}
                plan={byProject.get(r.project_id)}
                name={byProject.get(r.project_id)?.name ?? "Task"}
                doing={doing[r.id]}
                onApprove={approveNode}
                onCancel={cancelRun}
                onExpand={setPreviewPath}
              />
            ))}
          </section>
        )}
        {!loaded ? (
          <p className="muted">Loading tasks…</p>
        ) : shown.length === 0 ? (
          <section className="card">
            <h2>Planned</h2>
            <p className="muted">No tasks yet. Create one here, or ask in chat.</p>
          </section>
        ) : (
          <>
            {planned.length > 0 && (
              <section className="card" aria-label="Planned">
                <h2>
                  Planned <span className="badge">{planned.length}</span>
                </h2>
                {planned.map(card)}
              </section>
            )}
            {finished.length > 0 && (
              <section className="card" aria-label="Finished">
                <h2>
                  Finished <span className="badge">{finished.length}</span>
                </h2>
                {finished.map(card)}
              </section>
            )}
          </>
        )}
      </div>
      </div>
      {previewPath ? <ArtifactPreview key={previewPath} path={previewPath} onClose={() => setPreviewPath(null)} /> : null}
    </div>
  );
}

type Decide = (runId: string, nodeId: string, approve: boolean) => Promise<void>;

/** One task: what it is, where it stands in plain words, and the one thing to do next. */
function TaskRow({
  plan: p,
  last,
  next,
  schedules,
  open,
  onOpen,
  onRun,
  onLifecycle,
  onWeekly,
  onToggle,
  onApprove,
  onCancel,
  onExpand,
}: {
  plan: ProjectPlan;
  last: ProjectRunRecord | undefined;
  next: string | undefined;
  schedules: readonly ProjectSchedule[];
  open: boolean;
  onOpen: (open: boolean) => void;
  onRun: (projectId: string) => Promise<void>;
  onLifecycle: (id: string, action: "activate" | "pause" | "archive") => Promise<void>;
  onWeekly: (projectId: string) => Promise<void>;
  onToggle: (scheduleId: string, enabled: boolean) => Promise<void>;
  onApprove: Decide;
  onCancel: (runId: string) => Promise<void>;
  onExpand: (path: string) => void;
}) {
  const busy = last !== undefined && LIVE.has(last.status);
  const active = p.status === "active";
  const ended = last?.ended_at ? whenText(last.ended_at) : "";
  const state = busy
    ? (WORDS[last.status] ?? last.status)
    : !active
      ? p.status === "paused"
        ? "Paused"
        : "Not active yet"
      : next
        ? `Next: ${whenText(next)}`
        : last
          ? [WORDS[last.status] ?? last.status, ended].filter(Boolean).join(" · ")
          : "Ready";
  const Icon = busy ? LoaderCircle : !active ? Pause : next ? CalendarClock : last?.status === "failed" ? TriangleAlert : last ? Check : ListChecks;
  return (
    <article className={`plan-card task-card ${open ? "open" : ""} ${busy ? "busy" : ""}`} aria-label={p.name}>
      <header>
        <Icon size={15} className={busy ? "task-icon spin" : last?.status === "failed" && !next ? "task-icon bad" : "task-icon"} aria-hidden />
        <button type="button" className="task-open" aria-expanded={open} onClick={() => onOpen(!open)}>
          <strong>{p.name}</strong>
          {p.version > 1 && <span className="muted">version {p.version}</span>}
        </button>
        <span className="task-state">{state}</span>
      </header>
      <p className="plan-desc">{p.description}</p>
      {schedules.map((s) => (
        <label className="check task-when" key={s.id}>
          <input
            type="checkbox"
            checked={s.enabled}
            aria-label={`Every ${DAYS[s.weekday]} at ${clock(s)}`}
            onChange={(e) => void onToggle(s.id, e.target.checked)}
          />
          Every {DAYS[s.weekday]} at {clock(s)}
          <span className="muted">{s.enabled ? s.timezone : "off"}</span>
        </label>
      ))}
      <div className="plan-actions">
        {active ? (
          <button type="button" className="primary small" aria-label={`Run ${p.name}`} disabled={busy} onClick={() => void onRun(p.id)}>
            {last && !next ? <RotateCw size={12} aria-hidden /> : <Play size={12} aria-hidden />}
            {busy ? "Running" : last && !next ? "Run again" : "Run now"}
          </button>
        ) : (
          <button type="button" className="primary small" aria-label={`Activate ${p.name}`} onClick={() => void onLifecycle(p.id, "activate")}>
            Activate
          </button>
        )}
        {active && schedules.length === 0 && (
          <button type="button" className="ghost small" aria-label={`Schedule weekly ${p.name}`} onClick={() => void onWeekly(p.id)}>
            <CalendarClock size={12} aria-hidden /> Weekly
          </button>
        )}
        <button type="button" className="ghost small" aria-expanded={open} onClick={() => onOpen(!open)}>
          <ChevronDown size={13} className={open ? "turned" : undefined} aria-hidden /> {open ? "Hide details" : "Details"}
        </button>
        <span className="plan-actions-end">
          {active && (
            <button type="button" className="ghost small" aria-label={`Pause ${p.name}`} title="Stop its schedule until you activate it again" onClick={() => void onLifecycle(p.id, "pause")}>
              Pause
            </button>
          )}
          <button type="button" className="ghost small" aria-label={`Archive ${p.name}`} title="Take it off this list; its files stay" onClick={() => void onLifecycle(p.id, "archive")}>
            <Archive size={12} aria-hidden /> Archive
          </button>
        </span>
      </div>
      {open &&
        (last && !busy ? (
          <RunCard run={last} plan={p} name="" onApprove={onApprove} onCancel={onCancel} onExpand={onExpand} />
        ) : (
          <TaskSteps steps={p.nodes.map((n) => ({ node_id: n.id, title: n.title, status: "pending" }))} />
        ))}
    </article>
  );
}

function clock(s: { hour: number; minute: number }): string {
  return `${String(s.hour).padStart(2, "0")}:${String(s.minute).padStart(2, "0")}`;
}

/** One run: its steps as they happen, a decision when one is needed, and the files it made. */
function RunCard({
  run,
  plan,
  name,
  doing,
  onApprove,
  onCancel,
  onExpand,
}: {
  run: ProjectRunRecord;
  plan: ProjectPlan | undefined;
  name: string;
  doing?: Readonly<Record<string, string>> | undefined;
  onApprove: Decide;
  onCancel: (runId: string) => Promise<void>;
  onExpand: (path: string) => void;
}) {
  const live = !TERMINAL.has(run.status);
  const waiting = run.node_states.filter((n) => n.status === "waiting_approval");
  const files = run.artifacts ?? [];
  const checked = (run.effects ?? []).length > 0 && (run.effects ?? []).every((e) => e.status === "confirmed");
  return (
    <article className={live ? "run-card live" : "run-card"}>
      {name && (
        <header>
          <strong>{name}</strong>
          <span className="task-state">{WORDS[run.status] ?? run.status}</span>
        </header>
      )}
      {run.error ? <div className="notice-inline">{run.error}</div> : null}
      <TaskSteps steps={inOrder(run.node_states, plan)} doing={doing ?? {}} />
      {waiting.map((n) => (
        <div key={n.node_id} className="run-actions">
          <span>{n.title}</span>
          <button type="button" className="primary small" aria-label={`Approve ${n.node_id}`} onClick={() => void onApprove(run.id, n.node_id, true)}>
            Approve
          </button>
          <button type="button" className="danger small" aria-label={`Deny ${n.node_id}`} onClick={() => void onApprove(run.id, n.node_id, false)}>
            Deny
          </button>
        </div>
      ))}
      {files.length > 0 && (
        <div className="artifact-stack">
          <p className="muted">
            {files.length === 1 ? "1 file saved" : `${files.length} files saved`}
            {checked && " and checked"}
          </p>
          {files.map((a) => (
            <ArtifactCard key={a} path={a} name={a.split(/[/\\]/).pop()} expanded onExpand={onExpand} />
          ))}
        </div>
      )}
      {live && (
        <div className="run-actions">
          <button type="button" className="ghost small" aria-label={`Cancel project run ${run.id}`} onClick={() => void onCancel(run.id)}>
            Stop
          </button>
        </div>
      )}
    </article>
  );
}
