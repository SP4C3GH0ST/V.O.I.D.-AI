import type { AgentDefinition, AgentLifecycle, AgentRunRecord } from "@void/contracts";
import { useCallback, useEffect, useState } from "react";
import { satelliteColor } from "../core/visual";
import type { VoidState } from "../useVoid";

const TOOL_OPTIONS: { name: string; label: string }[] = [
  { name: "web_search", label: "Web search" },
  { name: "news_search", label: "News search" },
  { name: "read_article", label: "Read an encyclopedia article" },
  { name: "read_page", label: "Read a page" },
  { name: "create_spreadsheet", label: "Create spreadsheet" },
  { name: "create_document", label: "Create document" },
  { name: "create_note", label: "Create note" },
  { name: "take_screenshot", label: "Take screenshot (only when asked)" },
];

const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);

export function Agents({ state }: { state: VoidState }) {
  const [notice, setNotice] = useState<string | null>(null);
  const [definitions, setDefinitions] = useState<AgentDefinition[]>([]);
  const [agentRuns, setAgentRuns] = useState<AgentRunRecord[]>([]);

  // Trio quick-create
  const [trioTopic, setTrioTopic] = useState("solar policy");

  // Custom proposal form
  const [name, setName] = useState("");
  const [purpose, setPurpose] = useState("");
  const [instruction, setInstruction] = useState("");
  const [tools, setTools] = useState<string[]>(["web_search", "read_page"]);
  const [scopesText, setScopesText] = useState("project:solar-policy");
  const [lifecycle, setLifecycle] = useState<AgentLifecycle>("persistent");
  const [timeoutSeconds, setTimeoutSeconds] = useState("300");
  const [maxSteps, setMaxSteps] = useState("6");
  const [maxChildren, setMaxChildren] = useState("0");
  const [costBudget, setCostBudget] = useState("0");

  // Run panel
  const [runAgentId, setRunAgentId] = useState("");
  const [taskText, setTaskText] = useState("");

  const reload = useCallback(async () => {
    const [defs, runs] = await Promise.all([window.void.listAgents(), window.void.listAgentRuns()]);
    if (defs.ok) setDefinitions(defs.value);
    else setNotice(defs.error);
    if (runs.ok) setAgentRuns(runs.value);
    else setNotice(runs.error);
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEffect(() => {
    return state.subscribe((e) => {
      if (e.type.startsWith("agent.")) void reload();
    });
  }, [state, reload]);

  const activeRuns = state.core.runs;
  const cancelChatRun = async (id: string) => {
    const r = await window.void.cancelRun(id);
    setNotice(r.ok ? null : r.error);
  };

  const createTrio = async () => {
    const r = await window.void.proposeTrio(trioTopic.trim());
    if (r.ok) {
      setNotice(`Proposed ${r.value.length} draft agents. Activate them below to approve.`);
      void reload();
    } else {
      setNotice(r.error);
    }
  };

  const toggleTool = (tool: string) => {
    setTools((prev) => (prev.includes(tool) ? prev.filter((t) => t !== tool) : [...prev, tool]));
  };

  const propose = async () => {
    const r = await window.void.proposeAgent({
      name: name.trim(),
      purpose: purpose.trim(),
      instruction: instruction.trim(),
      tool_allowlist: tools,
      memory_scopes: scopesText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      lifecycle,
      timeout_seconds: Number(timeoutSeconds),
      max_steps: Number(maxSteps),
      max_children: Number(maxChildren),
      cost_budget_usd: Number(costBudget),
      model_policy_id: "local-default",
      model: "",
    });
    if (r.ok) {
      setNotice(`Proposed ${r.value.name} v${r.value.version} as a draft.`);
      void reload();
    } else {
      setNotice(r.error);
    }
  };

  const lifecycleAction = async (id: string, action: "activate" | "pause" | "retire") => {
    const r = await window.void.agentLifecycle(id, action);
    if (r.ok) {
      setNotice(null);
      void reload();
    } else {
      setNotice(r.error);
    }
  };

  const startRun = async () => {
    if (!runAgentId || !taskText.trim()) return;
    const r = await window.void.createAgentRun(runAgentId, { input_text: taskText.trim() });
    if (r.ok) {
      setNotice(null);
      void reload();
    } else {
      setNotice(r.error);
    }
  };

  const cancelAgentRun = async (id: string) => {
    const r = await window.void.cancelAgentRun(id);
    if (r.ok) void reload();
    else setNotice(r.error);
  };

  const activeDefinitions = definitions.filter((d) => d.status === "active");

  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Agents</h1>
        <p className="muted">
          Specialists you approve. VOID creates and runs them itself within fixed tool, scope, time and
          budget limits; a draft can never run until you activate it.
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
        <h2>Agent factory</h2>
        <p className="muted">
          Quick-start a read-only Researcher, a Writer, and a Reviewer for a topic. They arrive as drafts:
          nothing runs until you activate each one.
        </p>
        <div className="hud-form">
          <div className="hud-row">
            <label className="hud-field" htmlFor="agent-trio-topic">
              <span className="hud-label">Topic</span>
              <input
                id="agent-trio-topic"
                className="hud-input"
                aria-label="Trio topic"
                value={trioTopic}
                onChange={(e) => setTrioTopic(e.target.value)}
                placeholder="solar policy"
              />
            </label>
            <div className="hud-actions">
              <button
                type="button"
                className="hud-btn"
                onClick={() => void createTrio()}
                disabled={!trioTopic.trim()}
              >
                Create research trio
              </button>
            </div>
          </div>

          <h3 className="hud-label" style={{ margin: "6px 0 0", opacity: 0.7 }}>
            Or propose your own specialist
          </h3>

          <div className="hud-row">
            <label className="hud-field" htmlFor="agent-name">
              <span className="hud-label">Name</span>
              <input
                id="agent-name"
                className="hud-input"
                aria-label="Agent name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Solar Researcher"
              />
            </label>
            <label className="hud-field" htmlFor="agent-lifecycle">
              <span className="hud-label">Lifecycle</span>
              <select
                id="agent-lifecycle"
                className="hud-select"
                aria-label="Agent lifecycle"
                value={lifecycle}
                onChange={(e) => setLifecycle(e.target.value as AgentLifecycle)}
              >
                <option value="persistent">Persistent (kept after restart)</option>
                <option value="temporary">Temporary</option>
              </select>
            </label>
          </div>

          <label className="hud-field" htmlFor="agent-purpose">
            <span className="hud-label">Purpose</span>
            <input
              id="agent-purpose"
              className="hud-input"
              aria-label="Agent purpose"
              value={purpose}
              onChange={(e) => setPurpose(e.target.value)}
              placeholder="What this specialist is for"
            />
          </label>

          <label className="hud-field" htmlFor="agent-instruction">
            <span className="hud-label">Instruction</span>
            <textarea
              id="agent-instruction"
              className="hud-textarea"
              aria-label="Agent instruction"
              rows={4}
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              placeholder="Role rules the agent must follow. No passwords or keys."
            />
          </label>

          <fieldset className="hud-checks">
            <legend>Allowed tools</legend>
            {TOOL_OPTIONS.map((t) => {
              const on = tools.includes(t.name);
              return (
                <label key={t.name} className={`hud-check${on ? " on" : ""}`}>
                  <input
                    type="checkbox"
                    aria-label={t.label}
                    checked={on}
                    onChange={() => toggleTool(t.name)}
                  />
                  {t.label}
                </label>
              );
            })}
          </fieldset>

          <div className="hud-row tight">
            <label className="hud-field" htmlFor="agent-scopes">
              <span className="hud-label">Memory scopes</span>
              <input
                id="agent-scopes"
                className="hud-input"
                aria-label="Memory scopes"
                value={scopesText}
                onChange={(e) => setScopesText(e.target.value)}
                placeholder="global, project:name"
              />
            </label>
            <label className="hud-field" htmlFor="agent-timeout">
              <span className="hud-label">Timeout (seconds)</span>
              <input
                id="agent-timeout"
                className="hud-input"
                aria-label="Timeout seconds"
                inputMode="numeric"
                value={timeoutSeconds}
                onChange={(e) => setTimeoutSeconds(e.target.value)}
              />
            </label>
            <label className="hud-field" htmlFor="agent-max-steps">
              <span className="hud-label">Max steps</span>
              <input
                id="agent-max-steps"
                className="hud-input"
                aria-label="Max steps"
                inputMode="numeric"
                value={maxSteps}
                onChange={(e) => setMaxSteps(e.target.value)}
              />
            </label>
            <label className="hud-field" htmlFor="agent-max-children">
              <span className="hud-label">Max child agents</span>
              <input
                id="agent-max-children"
                className="hud-input"
                aria-label="Max children"
                inputMode="numeric"
                value={maxChildren}
                onChange={(e) => setMaxChildren(e.target.value)}
              />
            </label>
            <label className="hud-field" htmlFor="agent-cost">
              <span className="hud-label">Cost budget (USD)</span>
              <input
                id="agent-cost"
                className="hud-input"
                aria-label="Cost budget USD"
                inputMode="decimal"
                value={costBudget}
                onChange={(e) => setCostBudget(e.target.value)}
              />
            </label>
          </div>

          <div className="hud-actions">
            <button
              type="button"
              className="hud-btn"
              onClick={() => void propose()}
              disabled={!name.trim() || !purpose.trim() || !instruction.trim() || tools.length === 0}
            >
              Propose agent
            </button>
          </div>
          <p className="hud-hint">
            Proposals are saved as drafts. The factory rejects unknown tools, wildcard memory scopes,
            unbounded budgets, and instructions containing passwords or keys.
          </p>
        </div>
      </section>

      <section className="card">
        <h2>
          Specialists <span className="badge">{definitions.length}</span>
        </h2>
        {definitions.length === 0 ? (
          <p className="muted">No specialists yet. Create a trio or propose your own above.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Agent</th>
                <th scope="col">Status</th>
                <th scope="col">Tools and scopes</th>
                <th scope="col">Limits</th>
                <th scope="col">Model</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {definitions.map((d) => (
                <tr key={d.id}>
                  <td>
                    <strong>
                      {d.name} <span className="muted">v{d.version}</span>
                    </strong>
                    <div className="muted">{d.purpose}</div>
                    <div className="muted">{d.lifecycle}</div>
                  </td>
                  <td>
                    <span className={`run-chip ${d.status}`}>{d.status}</span>
                  </td>
                  <td>
                    <div>{d.tool_allowlist.join(", ")}</div>
                    <div className="muted">{d.memory_scopes.join(", ") || "no memory scopes"}</div>
                  </td>
                  <td className="muted">
                    {d.timeout_seconds}s · {d.max_steps} steps · {d.max_children} children · $
                    {d.cost_budget_usd.toFixed(2)}
                  </td>
                  <td className="muted">{d.model}</td>
                  <td>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {d.status === "draft" || d.status === "paused" ? (
                        <button
                          type="button"
                          className="ghost small"
                          aria-label={`Activate ${d.name}`}
                          onClick={() => void lifecycleAction(d.id, "activate")}
                        >
                          Activate
                        </button>
                      ) : null}
                      {d.status === "active" ? (
                        <>
                          <button
                            type="button"
                            className="ghost small"
                            aria-label={`Pause ${d.name}`}
                            onClick={() => void lifecycleAction(d.id, "pause")}
                          >
                            Pause
                          </button>
                          <button
                            type="button"
                            className="primary small"
                            aria-label={`Run ${d.name}`}
                            onClick={() => {
                              setRunAgentId(d.id);
                              setNotice(null);
                            }}
                          >
                            Run
                          </button>
                        </>
                      ) : null}
                      {d.status !== "retired" ? (
                        <button
                          type="button"
                          className="ghost small"
                          aria-label={`Retire ${d.name}`}
                          onClick={() => void lifecycleAction(d.id, "retire")}
                        >
                          Retire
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
        <h2>Run an agent</h2>
        {activeDefinitions.length === 0 ? (
          <p className="muted">Activate a specialist first, then it can be run here.</p>
        ) : (
          <div className="hud-form">
            <label className="hud-field" htmlFor="agent-run-select">
              <span className="hud-label">Agent</span>
              <select
                id="agent-run-select"
                className="hud-select"
                aria-label="Agent to run"
                value={runAgentId}
                onChange={(e) => setRunAgentId(e.target.value)}
              >
                <option value="">Choose an active agent…</option>
                {activeDefinitions.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} v{d.version}
                  </option>
                ))}
              </select>
            </label>
            <label className="hud-field" htmlFor="agent-task">
              <span className="hud-label">Task</span>
              <textarea
                id="agent-task"
                className="hud-textarea"
                aria-label="Agent task"
                rows={3}
                value={taskText}
                onChange={(e) => setTaskText(e.target.value)}
                placeholder="Give the agent one bounded task"
              />
            </label>
            <div className="hud-actions">
              <button
                type="button"
                className="hud-btn"
                onClick={() => void startRun()}
                disabled={!runAgentId || !taskText.trim()}
              >
                Run agent
              </button>
            </div>
          </div>
        )}
      </section>

      <section className="card">
        <h2>
          Agent runs <span className="badge">{agentRuns.length}</span>
        </h2>
        {agentRuns.length === 0 ? (
          <p className="muted">No agent runs yet.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Run</th>
                <th scope="col">Status</th>
                <th scope="col">Task</th>
                <th scope="col">Model and usage</th>
                <th scope="col">Result</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {agentRuns.map((r) => (
                <tr key={r.id}>
                  <td>
                    <code>{r.id.slice(0, 8)}</code>
                    <div className="muted">
                      depth {r.depth}
                      {r.parent_run_id ? ` · child of ${r.parent_run_id.slice(0, 8)}` : ""}
                    </div>
                  </td>
                  <td>
                    <span className={`run-chip ${r.status}`}>{r.status}</span>
                  </td>
                  <td>{r.input_text}</td>
                  <td className="muted">
                    <div>{r.model}</div>
                    <div>{r.usage ? JSON.stringify(r.usage) : ""}</div>
                  </td>
                  <td>
                    {r.error ? <span className="notice-inline">{r.error}</span> : null}
                    {r.output_text ? (
                      <details>
                        <summary>Output</summary>
                        <pre style={{ whiteSpace: "pre-wrap", margin: "6px 0 0" }}>{r.output_text}</pre>
                      </details>
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td>
                    {!TERMINAL.has(r.status) ? (
                      <button
                        type="button"
                        className="ghost small"
                        aria-label={`Cancel agent run ${r.id}`}
                        onClick={() => void cancelAgentRun(r.id)}
                      >
                        Cancel
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="card">
        <h2>Active chat runs ({activeRuns.length})</h2>
        <p className="muted">Each active chat run appears here and as a light orbiting the brain.</p>
        {activeRuns.length === 0 ? (
          <p className="muted">Nothing is running.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Run</th>
                <th scope="col">Status</th>
                <th scope="col">Since</th>
                <th scope="col">Conversation</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {activeRuns.map((r) => (
                <tr key={r.id}>
                  <td>
                    <span className="sat" style={{ background: satelliteColor(r.id) }} aria-hidden />
                    <code>{r.id}</code>
                  </td>
                  <td>
                    <span className={`run-chip ${r.status}`}>{r.status}</span>
                  </td>
                  <td>{new Date(r.since).toLocaleTimeString()}</td>
                  <td>
                    <code>{r.conversationId?.slice(0, 8) ?? "-"}</code>
                  </td>
                  <td>
                    <button type="button" className="ghost small" onClick={() => void cancelChatRun(r.id)}>
                      Cancel
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
