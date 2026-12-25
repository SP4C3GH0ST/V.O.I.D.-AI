import type { MemoryItem } from "@void/contracts";
import { Plus, Search, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

export function Memory() {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [query, setQuery] = useState("");
  const [scopeFilter, setScopeFilter] = useState("");
  const [content, setContent] = useState("");
  const [scope, setScope] = useState("global");
  const [kind, setKind] = useState<MemoryItem["kind"]>("fact");
  const [privacy, setPrivacy] = useState<MemoryItem["privacy"]>("private");
  const [editing, setEditing] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    const r = await window.void.listMemories(query.trim() || undefined, scopeFilter.trim() || undefined);
    if (r.ok) {
      setItems(r.value);
      setNotice(null);
    } else {
      setNotice(r.error);
    }
  }, [query, scopeFilter]);

  useEffect(() => {
    void load();
  }, [load]);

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
      void load();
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
      void load();
    } else {
      setNotice(r.error);
    }
  };

  const forget = async (id: string) => {
    const r = await window.void.deleteMemory(id);
    if (r.ok) void load();
    else setNotice(r.error);
  };

  return (
    <section className="screen" aria-label="Memory">
      <header className="screen-head">
        <h1>Memory</h1>
        <p className="muted">Canonical local memories stored in PostgreSQL with pgvector. Secrets and passwords are blocked.</p>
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

      <div className="card">
        <h2>
          Stored memories <span className="badge">{items.length}</span>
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

        {items.length === 0 ? (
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
              {items.map((m) => (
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
                  <td className="muted">{m.source}</td>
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
    </section>
  );
}
