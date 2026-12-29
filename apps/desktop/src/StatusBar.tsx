import { useEffect, useState } from "react";
import type { VoidState } from "./useVoid";

interface TaskMeter {
  model: string;
  mode: string;
  phase: string;
  promptTokens: number | null;
  completionTokens: number | null;
  liveOut: number;
  tools: number;
  tool: string | null;
  startedAt: number | null;
}

const EMPTY: TaskMeter = {
  model: "",
  mode: "",
  phase: "idle",
  promptTokens: null,
  completionTokens: null,
  liveOut: 0,
  tools: 0,
  tool: null,
  startedAt: null,
};

const NOTICE_KEY = "void.notice.revealed";
const INBOX_KEY = "void.inbox.read.v1";

function shortModel(model: string): string {
  return model.replace(/^ollama\//, "") || "auto";
}

function savedMode(): string {
  try {
    const mode = localStorage.getItem("void.mode.v1");
    return mode === "quick" || mode === "deep" ? mode : "balanced";
  } catch {
    return "balanced";
  }
}

function savedModel(fallback: string): string {
  try {
    const picked = localStorage.getItem("void.model.v1");
    return picked && picked !== "auto" ? picked : fallback;
  } catch {
    return fallback;
  }
}

function tokensOf(usage: unknown): { prompt: number | null; completion: number | null } {
  if (!usage || typeof usage !== "object") return { prompt: null, completion: null };
  const row = usage as Record<string, unknown>;
  const prompt = Number(row.prompt_tokens ?? row.input_tokens);
  const completion = Number(row.completion_tokens ?? row.output_tokens);
  return {
    prompt: Number.isFinite(prompt) ? prompt : null,
    completion: Number.isFinite(completion) ? completion : null,
  };
}

function elapsed(startedAt: number | null, now: number): string {
  if (!startedAt) return "0s";
  const sec = Math.max(0, Math.round((now - startedAt) / 1000));
  if (sec < 60) return `${sec}s`;
  return `${Math.floor(sec / 60)}m ${sec % 60}s`;
}

function revealedIds(): Set<string> {
  try {
    const raw = JSON.parse(localStorage.getItem(NOTICE_KEY) ?? "{}") as Record<string, unknown>;
    return new Set(raw && typeof raw === "object" ? Object.keys(raw) : []);
  } catch {
    return new Set();
  }
}

function inboxRead(): Set<string> {
  try {
    const raw = JSON.parse(localStorage.getItem(INBOX_KEY) ?? "[]") as unknown;
    return new Set(Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

/** Bottom strip: live task numbers that are not already on the top bar. */
export function StatusBar({ state }: { state: VoidState }) {
  const fallback = state.caps?.default_model ?? "ollama/gemma4:12b";
  const [meter, setMeter] = useState<TaskMeter>(() => ({
    ...EMPTY,
    model: savedModel(fallback),
    mode: savedMode(),
  }));
  const [now, setNow] = useState(() => Date.now());
  const [unreadNotices, setUnreadNotices] = useState(0);
  const [unreadInbox, setUnreadInbox] = useState(0);
  const [chats, setChats] = useState(0);
  const [liveTasks, setLiveTasks] = useState(0);
  const [waiting, setWaiting] = useState(0);

  useEffect(() => {
    const tick = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, []);

  useEffect(() => {
    setMeter((cur) => ({
      ...cur,
      model: cur.phase === "idle" ? savedModel(fallback) : cur.model,
      mode: savedMode(),
    }));
  }, [fallback]);

  useEffect(() => {
    const notices = state.companion?.notices ?? [];
    const seen = revealedIds();
    setUnreadNotices(notices.filter((n) => !seen.has(String(n.id))).length);
  }, [state.companion?.notices, now]);

  useEffect(() => {
    let stop = false;
    const load = async () => {
      const [conv, plans, runs] = await Promise.all([
        window.void.listConversations(),
        window.void.listProjects(),
        window.void.listProjectRuns(),
      ]);
      if (stop) return;
      if (conv.ok) setChats(conv.value.length);
      const runList = runs.ok ? runs.value : [];
      const planList = plans.ok ? plans.value : [];
      const live = runList.filter((r) => r.status === "queued" || r.status === "running" || r.status === "waiting_approval");
      setLiveTasks(live.length);
      setWaiting(runList.filter((r) => r.status === "waiting_approval").length);

      const read = inboxRead();
      const ids: string[] = [];
      for (const run of runList) {
        if (run.status === "waiting_approval") ids.push(`approval:${run.id}`);
      }
      if (plans.ok) {
        const found = await Promise.all(planList.map((plan) => window.void.listProjectSchedules(plan.id)));
        if (stop) return;
        const schedules = found.flatMap((s) => (s.ok ? s.value : []));
        const byId = new Map(planList.map((p) => [p.id, p]));
        for (const sched of schedules) {
          const plan = byId.get(sched.project_id);
          if (!plan || plan.status === "archived") continue;
          if (sched.enabled && plan.status === "active") ids.push(`schedule:${sched.id}:${sched.next_run_at}`);
        }
        const dayAgo = Date.now() - 24 * 60 * 60 * 1000;
        const finished = new Set<string>();
        for (const run of runList) {
          if (run.status !== "succeeded" || !run.ended_at) continue;
          if (new Date(run.ended_at).getTime() < dayAgo) continue;
          if (!schedules.some((s) => s.project_id === run.project_id)) continue;
          if (finished.has(run.project_id)) continue;
          finished.add(run.project_id);
          ids.push(`done:${run.id}`);
        }
      }
      setUnreadInbox(ids.filter((id) => !read.has(id)).length);
    };
    void load();
    const tick = window.setInterval(() => void load(), 8000);
    const off = state.subscribe((e) => {
      if (e.type.startsWith("project.") || e.type.startsWith("run.")) void load();
    });
    return () => {
      stop = true;
      window.clearInterval(tick);
      off();
    };
  }, [state]);

  useEffect(() => {
    return state.subscribe((e) => {
      const p = e.payload as Record<string, unknown>;
      if (e.type === "conversation.user_submitted") {
        const model = typeof p.model === "string" ? p.model : savedModel(fallback);
        const mode = p.deep === true ? "deep" : p.reasoning === false ? "quick" : "balanced";
        setMeter({
          model,
          mode,
          phase: "queued",
          promptTokens: null,
          completionTokens: null,
          liveOut: 0,
          tools: 0,
          tool: null,
          startedAt: Date.parse(e.timestamp) || Date.now(),
        });
        return;
      }
      if (e.type === "run.state.changed") {
        const status = String(p.status ?? "");
        setMeter((cur) => ({
          ...cur,
          phase: status === "running" && cur.liveOut > 0 ? "writing" : status || cur.phase,
        }));
        return;
      }
      if (e.type === "model.stream.delta") {
        const delta = String(p.delta ?? "");
        setMeter((cur) => ({
          ...cur,
          phase: "writing",
          liveOut: cur.liveOut + Math.max(1, Math.ceil(delta.length / 4)),
        }));
        return;
      }
      if (e.type === "tool.started") {
        setMeter((cur) => ({
          ...cur,
          phase: "tool",
          tools: cur.tools + 1,
          tool: String(p.label ?? p.tool ?? "tool"),
        }));
        return;
      }
      if (e.type === "tool.executed" || e.type === "tool.denied") {
        setMeter((cur) => ({ ...cur, tool: null, phase: cur.liveOut > 0 ? "writing" : "thinking" }));
        return;
      }
      if (e.type === "model.stream.completed") {
        const usage = tokensOf(p.usage);
        setMeter((cur) => ({
          ...cur,
          phase: "done",
          promptTokens: usage.prompt,
          completionTokens: usage.completion ?? cur.liveOut,
          tool: null,
        }));
      }
    });
  }, [fallback, state.subscribe]);

  const runs = state.core.runs.length;
  const approvals = state.core.status === "approval" ? 1 : 0;
  const thinkingModel = shortModel(meter.model || savedModel(fallback));
  const out = meter.completionTokens ?? (meter.liveOut > 0 ? meter.liveOut : null);
  const outLabel = meter.completionTokens != null ? String(meter.completionTokens) : out != null ? `~${out}` : "—";
  const inLabel = meter.promptTokens != null ? String(meter.promptTokens) : "—";

  return (
    <footer className="status-bar" aria-label="Task status">
      <span title="Model used for the current or last reply">Think {thinkingModel}</span>
      <span title="Reply mode">{meter.mode || savedMode()}</span>
      <span title="Prompt tokens in, completion tokens out">{`Tokens in ${inLabel} · out ${outLabel}`}</span>
      <span title="Current task phase">{meter.phase}</span>
      {meter.startedAt && meter.phase !== "idle" && meter.phase !== "done" && (
        <span title="Time on the current task">{elapsed(meter.startedAt, now)}</span>
      )}
      <span title="Tools started on this task">{`Tools ${meter.tools}`}</span>
      {meter.tool && <span title="Tool running now">{meter.tool}</span>}
      <span title="Active chat runs">{`Runs ${runs}`}</span>
      {approvals > 0 && <span title="Approvals waiting">{`Approvals ${approvals}`}</span>}
      <span className="status-right" title="Counts on this machine">
        <span title="Unread notifications">{`Notifs ${unreadNotices}`}</span>
        <span title="Unread inbox items">{`Inbox ${unreadInbox}`}</span>
        <span title="Saved chats">{`Chats ${chats}`}</span>
        <span title="Live tasks">{`Tasks ${liveTasks}`}</span>
        <span title="Tasks waiting for approval">{`Waiting ${waiting}`}</span>
      </span>
    </footer>
  );
}
