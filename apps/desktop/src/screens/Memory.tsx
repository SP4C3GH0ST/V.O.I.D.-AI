import type { MemoryItem } from "@void/contracts";
import { Plus, Search, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { SpeechCorrection } from "../../electron/bridge";
import type { VoidState } from "../useVoid";

type Tab = "memories" | "speech" | "notes";

function sourceBucket(m: MemoryItem): "owner" | "void" {
  const s = (m.source || "").toLowerCase();
  if (s === "owner" || s === "ui" || s === "manual") return "owner";
  return "void";
}

export function Memory({ state }: { state: VoidState }) {
  const [tab, setTab] = useState<Tab>("memories");
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [speech, setSpeech] = useState<SpeechCorrection[]>([]);
  const [query, setQuery] = useState("");
  const [scopeFilter, setScopeFilter] = useState("");
  const [content, setContent] = useState("");
  const [scope, setScope] = useState("global");
  const [kind, setKind] = useState<MemoryItem["kind"]>("fact");
  const [privacy, setPrivacy] = useState<MemoryItem["privacy"]>("private");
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

  const add = async () => {
    if (!content.trim()) return;
    const r = await window.void.createMemory({
      content: content.trim(),
      scope: scope.trim() || "global",
      kind,
      privacy,
      source: "owner",
    });
    if (r.ok) {
      setContent("");
      setNotice(null);
      void loadMemories();
    } else {
      setNotice(r.error);
    }
  };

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
    <section className="screen" aria-label="Memory">
      <header className="screen-head">
        <h1>Memory</h1>
        <p className="muted">
          Local memories, your notes, VOID notes, and speech corrections in Postgres. Secrets and passwords are blocked.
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

      <div className="card">
        <h2>Remember something</h2>
        <div className="hud-form">
          <label className="hud-field" htmlFor="mem-content">
            <span className="hud-label">Content</span>
            <textarea
              id="mem-content"
              className="hud-textarea"
              rows={3}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="Add a fact, preference, or decision for V.O.I.D. to remember across chats"
            />
          </label>
          <div className="hud-row tight">
            <label className="hud-field">
              <span className="hud-label">Scope</span>
              <input
                className="hud-input"
                aria-label="Scope"
                value={scope}
                onChange={(e) => setScope(e.target.value)}
                placeholder="global or project:name"
              />
            </label>
            <label className="hud-field">
              <span className="hud-label">Kind</span>
              <select
                className="hud-select"
                aria-label="Kind"
                value={kind}
                onChange={(e) => setKind(e.target.value as MemoryItem["kind"])}
              >
                <option value="fact">Fact</option>
                <option value="preference">Preference</option>
                <option value="decision">Decision</option>
                <option value="note">Note</option>
              </select>
            </label>
            <label className="hud-field">
              <span className="hud-label">Privacy</span>
              <select
                className="hud-select"
                aria-label="Privacy"
                value={privacy}
                onChange={(e) => setPrivacy(e.target.value as MemoryItem["privacy"])}
              >
                <option value="private">Private</option>
                <option value="shared">Shared</option>
              </select>
            </label>
          </div>
          <div className="hud-actions">
            <button type="button" className="hud-btn" onClick={() => void add()} disabled={!content.trim()}>
              <Plus size={14} aria-hidden /> Save memory
            </button>
          </div>
        </div>
      </div>

      <div className="db-tabs" role="tablist" aria-label="Memory sections">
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
          <h2>
            Stored memories <span className="badge">{shown.length}</span>
          </h2>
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
                    placeholder="Semantic search (pgvector)..."
                    style={{ flex: 1, clipPath: "none" }}
                  />
                </div>
              </label>
              <label className="hud-field">
                <span className="hud-label">Scope filter</span>
                <input
                  className="hud-input"
                  aria-label="Filter by scope"
                  value={scopeFilter}
                  onChange={(e) => setScopeFilter(e.target.value)}
                  placeholder="All scopes"
                />
              </label>
            </div>
          </div>

          {shown.length === 0 ? (
            <p className="muted">No memories stored yet.</p>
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
