/** A feature the backend does not have yet. States which phase adds it; offers no controls. */
export function Unavailable({ title, phase, summary }: { title: string; phase: string; summary: string }) {
  return (
    <section className="card unavailable" aria-label={`${title}: not available yet`}>
      <h2>
        {title} <span className="badge">arrives in {phase}</span>
      </h2>
      <p className="muted">{summary}</p>
    </section>
  );
}

export interface PlannedScreen {
  title: string;
  phase: string;
  summary: string;
  now: string;
}

export const PLANNED: Record<"projects" | "workflows" | "memory", PlannedScreen> = {
  projects: {
    title: "Projects & tasks",
    phase: "Phase 6",
    summary: "Durable projects with plans, tasks, artifacts and logs that survive restarts.",
    now: "There are no projects yet. Conversations on Home are the only work VOID tracks today.",
  },
  workflows: {
    title: "Workflows",
    phase: "Phase 6",
    summary: "Reusable workflows as graphs, with schedules and run history.",
    now: "No workflows exist and nothing is scheduled.",
  },
  memory: {
    title: "Memory",
    phase: "Phase 4",
    summary: "Search, sources, scope, edit and delete for what VOID remembers across conversations.",
    now: "VOID remembers only within a conversation. The conversation log is stored locally in Postgres.",
  },
};

export function PlannedScreenView({ screen }: { screen: PlannedScreen }) {
  return (
    <div className="screen">
      <header className="screen-head">
        <h1>{screen.title}</h1>
        <p className="muted">{screen.now}</p>
      </header>
      <Unavailable title={screen.title} phase={screen.phase} summary={screen.summary} />
    </div>
  );
}
