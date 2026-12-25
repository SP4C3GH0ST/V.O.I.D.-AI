import type { MemoryItem } from "@void/contracts";
import { Database as DbIcon, Search, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { SpeechCorrection } from "../../electron/bridge";
import type { VoidState } from "../useVoid";

type Tab = "memories" | "speech" | "notes";

function sourceBucket(m: MemoryItem): "owner" | "void" {
  const s = (m.source || "").toLowerCase();
  if (s === "owner" || s === "ui" || s === "manual") return "owner";
  return "void";
}

export function Database({ state }: { state: VoidState }) {
  const [tab, setTab] = useState<Tab>("memories");
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [speech, setSpeech] = useState<SpeechCorrection[]>([]);
  const [query, setQuery] = useState("");
  const [scopeFilter, setScopeFilter] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [speechEdit, setSpeechEdit] = useState<string | null>(null);
  const [speechMeant, setSpeechMeant] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const loadMemories = useCallback(async () => {
    const r = await window.void.listMemories(query.trim() || undefined, scopeFilter.trim() || undefined);
    if (r.ok) {
      setItems(r.value);
      setNotice(null);
    } else {
      setNotice(r.error);
    }
  }, [query, scopeFilter]);

  const loadSpeech = useCallback(async () => {
    const r = await window.void.listSpeechCorrections();
    if (r.ok) {
      setSpeech(r.value);
      setNotice(null);
    } else {
      setNotice(r.error);
    }
  }, []);

  useEffect(() => {
    void loadMemories();
  }, [loadMemories]);

  useEffect(() => {
    void loadSpeech();
  }, [loadSpeech]);

  useEffect(() => {
    return state.subscribe((ev) => {
      if (ev.type !== "memory.updated") return;
      void loadMemories();
      void loadSpeech();
    });
  }, [state, loadMemories, loadSpeech]);

  const ownerNotes = useMemo(() => items.filter((m) => sourceBucket(m) === "owner"), [items]);
  const voidNotes = useMemo(() => items.filter((m) => sourceBucket(m) === "void"), [items]);
  const shown = tab === "notes" ? [...ownerNotes, ...voidNotes] : items;

  const saveEdit = async (id: string) => {
    if (!editText.trim()) return;
    const r = await window.void.updateMemory(id, { content: editText.trim() });
    if (r.ok) {
      setEditing(null);
      setEditText("");
      void loadMemories();
    } else {
      setNotice(r.error);
    }
  };

  const forget = async (id: string) => {
    const r = await window.void.deleteMemory(id);
    if (r.ok) void loadMemories();
    else setNotice(r.error);
  };

  const saveSpeech = async (id: string) => {
    if (!speechMeant.trim()) return;
    const r = await window.void.updateSpeechCorrection(id, speechMeant.trim());
    if (r.ok) {
      setSpeechEdit(null);
      setSpeechMeant("");
      void loadSpeech();
    } else {
      setNotice(r.error);
    }
  };

  const dropSpeech = async (id: string) => {
    const r = await window.void.deleteSpeechCorrection(id);
    if (r.ok) void loadSpeech();
    else setNotice(r.error);
  };

  return (
    <section className="screen" aria-label="Database">
      <header className="screen-head">
        <h1>
          <DbIcon size={22} aria-hidden style={{ verticalAlign: "-3px", marginRight: 8 }} />
          Database
        </h1>
        <p className="muted">
          Everything V.O.I.D. stores in Postgres — your notes, its notes, speech corrections. Edit or forget anytime.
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

      <div className="db-tabs" role="tablist" aria-label="Database sections">
        {(
          [
            ["memories", `Memories (${items.length})`],
            ["speech", `Speech (${speech.length})`],
            ["notes", `By author (${ownerNotes.length} yours · ${voidNotes.length} VOID)`],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={`db-tab ${tab === id ? "active" : ""}`}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>

      {(tab === "memories" || tab === "notes") && (
        <div className="card">
          <div className="hud-form">
            <div className="hud-row">
              <label className="hud-field grow">
                <span className="hud-label">Search</span>
                <div className="stack-row" style={{ gap: 10 }}>
                  <Search size={14} aria-hidden style={{ color: "var(--accent)", flex: "none" }} />
                  <input
                    className="hud-input"
                    aria-label="Search memories"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Semantic search…"
                    style={{ flex: 1, clipPath: "none" }}
                  />
                </div>
              </label>
              <label className="hud-field">
                <span className="hud-label">Scope</span>
                <input
                  className="hud-input"
                  aria-label="Filter by scope"
                  value={scopeFilter}
                  onChange={(e) => setScopeFilter(e.target.value)}
                  placeholder="All"
                />
              </label>
            </div>
          </div>

          {shown.length === 0 ? (
            <p className="muted">No stored memories yet.</p>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Content</th>
                  <th>Scope</th>
                  <th>Kind</th>
                  <th>Source</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((m) => (
                  <tr key={m.id}>
                    <td>
                      {editing === m.id ? (
                        <div className="stack-row actions">
                          <input
                            className="hud-input"
                            aria-label="Edit memory content"
                            value={editText}
                            onChange={(e) => setEditText(e.target.value)}
                            style={{ flex: 1, minWidth: 180 }}
                          />
                          <button type="button" className="hud-btn" onClick={() => void saveEdit(m.id)}>
                            Save
                          </button>
                          <button type="button" className="ghost small" onClick={() => setEditing(null)}>
                            Cancel
                          </button>
                        </div>
                      ) : (
                        m.content
                      )}
                    </td>
                    <td>
                      <span className="badge">{m.scope}</span>
                    </td>
                    <td>{m.kind}</td>
                    <td>
                      <span className={`badge src-${sourceBucket(m)}`}>
                        {sourceBucket(m) === "owner" ? "yours" : "VOID"} · {m.source}
                      </span>
                    </td>
                    <td>
                      <div className="stack-row actions">
                        <button
                          type="button"
                          className="ghost small"
                          onClick={() => {
                            setEditing(m.id);
                            setEditText(m.content);
                          }}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="danger small"
                          aria-label={`Forget memory ${m.id}`}
                          onClick={() => void forget(m.id)}
                        >
                          <Trash2 size={13} aria-hidden /> Forget
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === "speech" && (
        <div className="card">
          <h2>
            Speech lexicon <span className="badge">{speech.length}</span>
          </h2>
          <p className="muted">When ASR mishears you, corrections land here and train future listening.</p>
          {speech.length === 0 ? (
            <p className="muted">No speech corrections yet.</p>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Heard</th>
                  <th>Meant</th>
                  <th>Hits</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {speech.map((row) => (
                  <tr key={row.id}>
                    <td>{row.heard}</td>
                    <td>
                      {speechEdit === row.id ? (
                        <div className="stack-row actions">
                          <input
                            className="hud-input"
                            aria-label="Edit meant phrase"
                            value={speechMeant}
                            onChange={(e) => setSpeechMeant(e.target.value)}
                            style={{ flex: 1, minWidth: 140 }}
                          />
                          <button type="button" className="hud-btn" onClick={() => void saveSpeech(row.id)}>
                            Save
                          </button>
                          <button type="button" className="ghost small" onClick={() => setSpeechEdit(null)}>
                            Cancel
                          </button>
                        </div>
                      ) : (
                        row.meant
                      )}
                    </td>
                    <td>{row.hits}</td>
                    <td>
                      <div className="stack-row actions">
                        <button
                          type="button"
                          className="ghost small"
                          onClick={() => {
                            setSpeechEdit(row.id);
                            setSpeechMeant(row.meant);
                          }}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="danger small"
                          aria-label={`Delete speech correction ${row.heard}`}
                          onClick={() => void dropSpeech(row.id)}
                        >
                          <Trash2 size={13} aria-hidden /> Forget
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
