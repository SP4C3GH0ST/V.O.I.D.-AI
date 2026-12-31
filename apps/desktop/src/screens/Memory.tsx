import type { MemoryItem } from "@void/contracts";
import { Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { SpeechCorrection } from "../../electron/bridge";
import type { VoidState } from "../useVoid";

type Tab = "memories" | "speech" | "notes";

/** Folders whose memories are about being heard and speaking. */
const SPEECH_FOLDERS = new Set(["speech", "voice"]);

function sourceBucket(m: MemoryItem): "owner" | "void" {
  const s = (m.source || "").toLowerCase();
  if (s === "owner" || s === "ui" || s === "manual") return "owner";
  return "void";
}

const folderOf = (m: MemoryItem) => m.scope || "notes";

export function Memory({ state }: { state: VoidState }) {
  const [tab, setTab] = useState<Tab>("memories");
  const [items, setItems] = useState<MemoryItem[]>([]);
  /** What a search found, or null when nothing is searched. The categories always count everything. */
  const [found, setFound] = useState<MemoryItem[] | null>(null);
  const [speech, setSpeech] = useState<SpeechCorrection[]>([]);
  const [query, setQuery] = useState("");
  const [scopeFilter, setScopeFilter] = useState("");
  const [kindFilter, setKindFilter] = useState("");
  const [folderFilter, setFolderFilter] = useState("");
  const [content, setContent] = useState("");
  const [scope, setScope] = useState("global");
  const [kind, setKind] = useState<MemoryItem["kind"]>("fact");
  const [privacy, setPrivacy] = useState<MemoryItem["privacy"]>("private");
  const [editing, setEditing] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [speechEdit, setSpeechEdit] = useState<string | null>(null);
  const [speechMeant, setSpeechMeant] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);

  const loadMemories = useCallback(async () => {
    const r = await window.void.listMemories();
    if (r.ok) setItems(r.value);
    setNotice(r.ok ? null : r.error);
  }, []);

  const wanted = query.trim();
  const search = useCallback(async () => {
    if (!wanted) return setFound(null);
    const r = await window.void.listMemories(wanted);
    if (r.ok) setFound(r.value);
    else setNotice(r.error);
  }, [wanted]);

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
    const later = setTimeout(() => void search(), 200);
    return () => clearTimeout(later);
  }, [search, items]);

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
  const aboutSpeech = useMemo(() => items.filter((m) => SPEECH_FOLDERS.has(folderOf(m))), [items]);
  const folderNames = useMemo(() => [...new Set(items.map(folderOf))].sort((x, y) => x.localeCompare(y)), [items]);
  const shown = (found ?? items).filter(
    (m) =>
      (!kindFilter || m.kind === kindFilter) &&
      (!folderFilter || folderOf(m) === folderFilter) &&
      folderOf(m).toLowerCase().includes(scopeFilter.trim().toLowerCase()),
  );
  const groups = useMemo(() => {
    if (tab === "notes")
      return [
        ["Saved by you", shown.filter((m) => sourceBucket(m) === "owner")],
        ["Saved by V.O.I.D.", shown.filter((m) => sourceBucket(m) === "void")],
      ].filter(([, rows]) => rows!.length > 0) as Array<[string, MemoryItem[]]>;
    const folders = new Map<string, MemoryItem[]>();
    for (const item of shown) folders.set(folderOf(item), [...(folders.get(folderOf(item)) ?? []), item]);
    return [...folders.entries()].sort(([x], [y]) => x.localeCompare(y));
  }, [shown, tab]);
  const kindCount = (k: MemoryItem["kind"]) => items.filter((m) => m.kind === k).length;
  const folderCount = (folder: string) => items.filter((m) => folderOf(m) === folder).length;
  const chosen = [folderFilter, kindFilter && `${kindFilter}s`].filter(Boolean).join(" · ");

  /** A category always shows its memories below, also when the speech list was open. */
  const choose = (next: { kind?: string; folder?: string }) => {
    if (tab === "speech") setTab("memories");
    setKindFilter(next.kind ?? "");
    setFolderFilter(next.folder ?? "");
  };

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
      setAdding(false);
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

  const table = (rows: MemoryItem[]) => (
    <table className="table memory-table">
      <thead>
        <tr>
          <th>Content</th>
          <th>Folder</th>
          <th>Kind</th>
          <th>Source</th>
          <th>Actions</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((m) => (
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
            <td className="memory-actions">
              <div className="row-actions">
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
  );

  const form = (
    <div className="hud-form memory-form">
      <label className="hud-field" htmlFor="mem-content">
        <span className="hud-label">Content</span>
        <textarea
          id="mem-content"
          className="hud-textarea"
          rows={3}
          autoFocus
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="Add a fact, preference, or decision for V.O.I.D. to remember across chats"
        />
      </label>
      <div className="hud-row tight">
        <label className="hud-field">
          <span className="hud-label">Folder</span>
          <input
            className="hud-input"
            aria-label="Scope"
            value={scope}
            onChange={(e) => setScope(e.target.value)}
            placeholder="global, or a folder name"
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
        <button type="button" className="ghost small" onClick={() => setAdding(false)}>
          Close
        </button>
      </div>
    </div>
  );

  return (
    <section className="screen" aria-label="Memory">
      <header className="screen-head">
        <h1>Memory</h1>
        <p className="muted">
          What V.O.I.D. remembers and uses in every chat. Choose a category to see its memories below. Speech
          corrections fix what the microphone misheard.
        </p>
        <div className="db-tabs" role="tablist" aria-label="Memory sections">
          {(
            [
              ["memories", `Memories (${items.length})`],
              ["speech", `Speech (${speech.length + aboutSpeech.length})`],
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
        <div className="db-tabs" role="group" aria-label="Memory classifications">
          <button
            type="button"
            className={`db-tab ${tab !== "speech" && !kindFilter && !folderFilter ? "active" : ""}`}
            aria-pressed={tab !== "speech" && !kindFilter && !folderFilter}
            onClick={() => choose({})}
          >
            All ({items.length})
          </button>
          {(["fact", "preference", "decision", "note"] as const).map((k) => {
            const on = tab !== "speech" && kindFilter === k;
            return (
              <button
                key={k}
                type="button"
                className={`db-tab ${on ? "active" : ""}`}
                aria-pressed={on}
                onClick={() => choose({ kind: on ? "" : k, folder: tab === "speech" ? "" : folderFilter })}
              >
                {k} ({kindCount(k)})
              </button>
            );
          })}
          {folderNames.map((folder) => {
            const on = tab !== "speech" && folderFilter === folder;
            return (
              <button
                key={folder}
                type="button"
                className={`db-tab ${on ? "active" : ""}`}
                aria-pressed={on}
                onClick={() => choose({ folder: on ? "" : folder, kind: tab === "speech" ? "" : kindFilter })}
              >
                {folder} ({folderCount(folder)})
              </button>
            );
          })}
        </div>
      </header>

      {notice && (
        <div className="notice" role="alert">
          {notice}
          <button type="button" className="ghost small" onClick={() => setNotice(null)}>
            Dismiss
          </button>
        </div>
      )}

      {tab !== "speech" && (
        <div className="card" aria-label="Stored memories" role="region">
          <div className="memory-head">
            <h2>
              {chosen || "Stored memories"} <span className="badge">{shown.length}</span>
            </h2>
            {!adding && (
              <button type="button" className="hud-btn" onClick={() => setAdding(true)}>
                <Plus size={14} aria-hidden /> Remember something
              </button>
            )}
          </div>
          {adding && form}
          <div className="memory-search">
            <label className="hud-field">
              <span className="hud-label">Search</span>
              <input
                className="hud-input"
                aria-label="Search memories"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search memories"
              />
            </label>
            <label className="hud-field">
              <span className="hud-label">Folder</span>
              <input
                className="hud-input"
                aria-label="Filter by scope"
                value={scopeFilter}
                onChange={(e) => setScopeFilter(e.target.value)}
                placeholder="All folders"
              />
            </label>
          </div>
          {shown.length === 0 ? (
            <p className="muted">{chosen || query || scopeFilter ? "No memories match." : "No memories stored yet."}</p>
          ) : (
            groups.map(([name, rows]) => (
              <div key={name} className="memory-group">
                <h3>
                  {name} <span className="badge">{rows.length}</span>
                </h3>
                {table(rows)}
              </div>
            ))
          )}
        </div>
      )}

      {tab === "speech" && (
        <div className="card">
          <h2>
            Speech corrections <span className="badge">{speech.length}</span>
          </h2>
          <p className="muted">
            Words the microphone got wrong, and what you meant. Say “I said X, not Y” and it is added here.
          </p>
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
          <div className="memory-group">
            <h3>
              Memories about speech and voice <span className="badge">{aboutSpeech.length}</span>
            </h3>
            {aboutSpeech.length === 0 ? <p className="muted">None yet.</p> : table(aboutSpeech)}
          </div>
        </div>
      )}
    </section>
  );
}
