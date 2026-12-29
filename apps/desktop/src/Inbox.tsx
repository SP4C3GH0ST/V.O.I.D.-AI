import { Mail } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ProjectPlan, ProjectRunRecord, ProjectSchedule } from "@void/contracts";
import type { VoidState } from "./useVoid";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const READ_KEY = "void.inbox.read.v1";
const VERSION_KEY = "void.inbox.seen-version.v1";

type InboxItem = {
  id: string;
  title: string;
  text: string;
  important: boolean;
};

function loadRead(): Set<string> {
  try {
    const raw = JSON.parse(localStorage.getItem(READ_KEY) ?? "[]") as unknown;
    return new Set(Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

function saveRead(ids: Set<string>) {
  localStorage.setItem(READ_KEY, JSON.stringify([...ids]));
}

/** Important VOID mail: scheduled tasks, approvals, and version updates. The bell stays for notifications. */
export function Inbox({ state, onOpenTasks }: { state: VoidState; onOpenTasks: () => void }) {
  const [panel, setPanel] = useState(false);
  const [items, setItems] = useState<InboxItem[]>([]);
  const [read, setRead] = useState(loadRead);
  const root = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    const next: InboxItem[] = [];
    const info = await window.void.shellInfo();
    if (info.ok) {
      const seen = localStorage.getItem(VERSION_KEY);
      if (!seen) localStorage.setItem(VERSION_KEY, info.value.version);
      else if (seen !== info.value.version) {
        next.push({
          id: `version:${info.value.version}`,
          title: "VOID update",
          text: `VOID ${info.value.version} is installed. Previous version was ${seen}.`,
          important: true,
        });
      }
    }

    const [plans, runs] = await Promise.all([window.void.listProjects(), window.void.listProjectRuns()]);
    const planList: ProjectPlan[] = plans.ok ? plans.value : [];
    const runList: ProjectRunRecord[] = runs.ok ? runs.value : [];
    const byId = new Map(planList.map((p) => [p.id, p]));
    const schedules: ProjectSchedule[] = [];
    if (plans.ok) {
      const found = await Promise.all(planList.map((plan) => window.void.listProjectSchedules(plan.id)));
      schedules.push(...found.flatMap((s) => (s.ok ? s.value : [])));
    }

    for (const run of runList) {
      const name = byId.get(run.project_id)?.name ?? "Task";
      if (run.status === "waiting_approval") {
        next.push({
          id: `approval:${run.id}`,
          title: `${name} needs approval`,
          text: "Research is done. Approve to save the report on this same run.",
          important: true,
        });
      }
    }

    for (const sched of schedules) {
      const plan = byId.get(sched.project_id);
      if (!plan || plan.status === "archived") continue;
      const day = DAYS[sched.weekday] ?? "Monday";
      const when = `${day} at ${String(sched.hour).padStart(2, "0")}:${String(sched.minute).padStart(2, "0")}`;
      if (!sched.enabled || plan.status !== "active") {
        next.push({
          id: `schedule-off:${sched.id}`,
          title: `${plan.name} schedule is off`,
          text: `Weekly ${when} is paused.`,
          important: false,
        });
        continue;
      }
      next.push({
        id: `schedule:${sched.id}:${sched.next_run_at}`,
        title: `${plan.name} is scheduled`,
        text: `Next run ${when}. Next time: ${new Date(sched.next_run_at).toLocaleString()}.`,
        important: true,
      });
    }

    const dayAgo = Date.now() - 24 * 60 * 60 * 1000;
    const finished = new Set<string>();
    for (const run of runList) {
      if (run.status !== "succeeded" || !run.ended_at) continue;
      if (new Date(run.ended_at).getTime() < dayAgo) continue;
      if (!schedules.some((s) => s.project_id === run.project_id)) continue;
      if (finished.has(run.project_id)) continue;
      finished.add(run.project_id);
      const name = byId.get(run.project_id)?.name ?? "Task";
      next.push({
        id: `done:${run.id}`,
        title: `${name} finished`,
        text: "The scheduled digest finished. It will not start again until the next scheduled time.",
        important: true,
      });
    }

    setItems(next);
  }, []);

  useEffect(() => {
    void load();
    const tick = window.setInterval(() => void load(), 8000);
    const off = state.subscribe((e) => {
      if (e.type.startsWith("project.")) void load();
    });
    return () => {
      window.clearInterval(tick);
      off();
    };
  }, [load, state]);

  useEffect(() => {
    if (!panel) return;
    const onDoc = (e: MouseEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setPanel(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [panel]);

  const unread = items.filter((item) => item.important && !read.has(item.id)).length;

  const markRead = (id: string) => {
    setRead((prev) => {
      const next = new Set(prev);
      next.add(id);
      saveRead(next);
      return next;
    });
  };

  return (
    <div className="notice-bell inbox" ref={root}>
      <button
        type="button"
        className="notice-bell-btn"
        aria-label={unread > 0 ? `${unread} unread inbox items` : "Inbox"}
        aria-expanded={panel}
        title="Inbox"
        data-testid="inbox"
        onClick={() => setPanel((p) => !p)}
      >
        <Mail size={16} strokeWidth={1.75} aria-hidden />
        {unread > 0 && <span className="notice-bell-dot" aria-hidden />}
      </button>
      {panel && (
        <div className="notice-bell-panel inbox-panel" role="dialog" aria-label="Inbox">
          <div className="inbox-head">
            <strong>Inbox</strong>
            <button
              type="button"
              className="ghost small"
              onClick={() => {
                onOpenTasks();
                setPanel(false);
              }}
            >
              Open tasks
            </button>
          </div>
          {items.length === 0 ? (
            <p className="muted">No scheduled tasks or updates.</p>
          ) : (
            <ul>
              {items.map((item) => (
                <li key={item.id} className={read.has(item.id) ? "" : "inbox-unread"}>
                  <strong>{item.title}</strong>
                  <p>{item.text}</p>
                  {!read.has(item.id) && (
                    <button type="button" className="ghost small" onClick={() => markRead(item.id)}>
                      Mark read
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
