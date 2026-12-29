import { useCallback, useEffect, useState } from "react";
import type { ProjectPlan, ProjectRunRecord } from "@void/contracts";

const LIVE = new Set(["queued", "running", "waiting_approval"]);

function statusLine(run: ProjectRunRecord, plan: ProjectPlan | undefined): string {
  const name = plan?.name ?? `Run ${run.id.slice(0, 8)}`;
  if (run.status === "waiting_approval") return `${name} needs your approval before the report is saved.`;
  if (run.status === "queued") return `${name} is queued.`;
  return `${name} is running.`;
}

/** Compact project approve / deny in chat. A finished task does not offer Start again. */
export function ChatProjectRuns({
  subscribe,
}: {
  subscribe: (fn: (e: { type: string }) => void) => () => void;
}) {
  const [runs, setRuns] = useState<ProjectRunRecord[]>([]);
  const [plans, setPlans] = useState<ProjectPlan[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [r, p] = await Promise.all([window.void.listProjectRuns(), window.void.listProjects()]);
    if (!r.ok) {
      setError(r.error);
      return;
    }
    setError(null);
    setRuns(r.value.filter((run) => LIVE.has(run.status)));
    if (p.ok) setPlans(p.value);
  }, []);

  useEffect(() => {
    void load();
    const tick = window.setInterval(() => void load(), 3000);
    const off = subscribe((e) => {
      if (e.type.startsWith("project.")) void load();
    });
    return () => {
      window.clearInterval(tick);
      off();
    };
  }, [load, subscribe]);

  const approve = async (runId: string, nodeId: string, ok: boolean) => {
    const r = await window.void.approveProjectNode(runId, nodeId, ok);
    if (!r.ok) setError(r.error);
    else void load();
  };

  const cancel = async (runId: string) => {
    const r = await window.void.cancelProjectRun(runId);
    if (!r.ok) setError(r.error);
    else void load();
  };

  const byProject = new Map(plans.map((p) => [p.id, p]));

  if (runs.length === 0 && !error) return null;

  return (
    <div className="chat-approvals" role="region" aria-label="Project runs">
      {runs.map((run) => {
        const waiting = run.node_states.filter((n) => n.status === "waiting_approval");
        return (
          <article key={run.id} className="chat-approval-card chat-approval-simple">
            <p className="chat-approval-preview">{statusLine(run, byProject.get(run.project_id))}</p>
            <div className="chat-approval-actions">
              {waiting.map((n) => (
                <span key={n.node_id} className="chat-approval-actions">
                  <button type="button" className="primary small" onClick={() => void approve(run.id, n.node_id, true)}>
                    Approve
                  </button>
                  <button type="button" className="ghost small" onClick={() => void approve(run.id, n.node_id, false)}>
                    Deny
                  </button>
                </span>
              ))}
              <button type="button" className="ghost small" onClick={() => void cancel(run.id)}>
                Cancel
              </button>
            </div>
          </article>
        );
      })}
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
