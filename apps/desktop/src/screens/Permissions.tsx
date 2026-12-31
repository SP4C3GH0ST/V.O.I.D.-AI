import { useCallback, useEffect, useMemo, useState } from "react";

type AccessApp = { name: string; granted: boolean; granted_at: number; missing?: boolean; group: string };
type Policy = {
  require_grant: boolean;
  focus_only_when_asked: boolean;
  never_interrupt_fullscreen: boolean;
};

type Group = { id: string; label: string; hint: string };

/** Owner control plane for which installed apps VOID may launch. Default deny. */
export function Permissions() {
  const [apps, setApps] = useState<AccessApp[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  /** The kind of app shown below; empty shows every app. */
  const [group, setGroup] = useState("");
  const [sure, setSure] = useState(false);
  const [policy, setPolicy] = useState<Policy>({
    require_grant: true,
    focus_only_when_asked: true,
    never_interrupt_fullscreen: true,
  });
  const [grantedCount, setGrantedCount] = useState(0);
  const [installedCount, setInstalledCount] = useState(0);
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<"all" | "granted" | "denied">("all");
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    const r = await window.void.listAccessApps();
    if (!r.ok) {
      setError(r.error);
      setLoading(false);
      return;
    }
    setError(null);
    setApps(r.value.apps);
    setGroups(r.value.groups);
    setPolicy(r.value.policy);
    setGrantedCount(r.value.granted_count);
    setInstalledCount(r.value.installed_count);
    setLoading(false);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const visible = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return apps.filter((a) => {
      if (group && a.group !== group) return false;
      if (filter === "granted" && !a.granted) return false;
      if (filter === "denied" && a.granted) return false;
      return !needle || a.name.toLowerCase().includes(needle);
    });
  }, [apps, group, filter, q]);
  const shownGroup = groups.find((g) => g.id === group);
  const sections = groups
    .map((g) => ({ ...g, apps: visible.filter((a) => a.group === g.id) }))
    .filter((g) => g.apps.length > 0);
  const waiting = visible.filter((a) => !a.granted);
  const allowed = visible.filter((a) => a.granted);

  // The question "really?" belongs to what was shown when it was asked.
  useEffect(() => setSure(false), [group, filter, q]);

  const grant = async (name: string) => {
    setBusy(name);
    const r = await window.void.grantAccess(name, true);
    setBusy(null);
    if (!r.ok) setError(r.error);
    else void load();
  };

  const revoke = async (name: string) => {
    setBusy(name);
    const r = await window.void.revokeAccess(name);
    setBusy(null);
    if (!r.ok) setError(r.error);
    else void load();
  };

  /** Allow (or take back) every app that is shown now: a category, a search, or the whole list. */
  const setAll = async (names: string[], allow: boolean) => {
    if (!sure) return setSure(true);
    setSure(false);
    setBusy("all");
    setNote(null);
    let done = 0;
    for (const name of names) {
      const r = allow ? await window.void.grantAccess(name, true) : await window.void.revokeAccess(name);
      if (!r.ok) {
        setError(`${name}: ${r.error}`);
        break;
      }
      done += 1;
    }
    setBusy(null);
    setNote(`${allow ? "Allowed" : "Took back"} ${done} ${done === 1 ? "app" : "apps"}.`);
    void load();
  };

  const patchPolicy = async (partial: Partial<Policy>) => {
    const next = { ...policy, ...partial };
    setPolicy(next);
    const r = await window.void.setAccessPolicy(partial);
    if (!r.ok) {
      setError(r.error);
      void load();
    } else {
      setPolicy(r.value);
    }
  };

  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Permissions</h1>
        <p>
          Exact control over which installed apps VOID may open. Default is deny. Grant only what you trust — VOID will
          not steal focus unless you ask, and will not interrupt a full-screen game or presentation.
        </p>
      </header>

      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}

      <section className="card" aria-labelledby="perm-policy-h">
        <h2 id="perm-policy-h">Security policy</h2>
        <div className="form-grid checks">
          <label className="check">
            <input
              type="checkbox"
              checked={policy.require_grant}
              onChange={(e) => void patchPolicy({ require_grant: e.target.checked })}
            />
            Require Grant before opening any app (recommended)
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={policy.focus_only_when_asked}
              onChange={(e) => void patchPolicy({ focus_only_when_asked: e.target.checked })}
            />
            Never steal focus unless I say focus / bring to front
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={policy.never_interrupt_fullscreen}
              onChange={(e) => void patchPolicy({ never_interrupt_fullscreen: e.target.checked })}
            />
            Never open or focus apps during full-screen games / presentations
          </label>
        </div>
        <p className="hint">
          {grantedCount} granted · {installedCount} installed on this PC. Speech and Listen use VOID&apos;s local system
          voice — not a separate tool. Grants are what VOID uses when chat or a task opens an app.
        </p>
      </section>

      <section className="card" aria-labelledby="perm-apps-h">
        <h2 id="perm-apps-h">
          {shownGroup?.label ?? "Installed apps"} <span className="badge">{visible.length}</span>
        </h2>
        <div className="db-tabs perm-cats" role="group" aria-label="App categories">
          <button
            type="button"
            className={`db-tab ${group ? "" : "active"}`}
            aria-pressed={!group}
            onClick={() => setGroup("")}
          >
            All apps ({apps.length})
          </button>
          {groups.map((g) => {
            const count = apps.filter((a) => a.group === g.id).length;
            if (count === 0) return null;
            return (
              <button
                key={g.id}
                type="button"
                className={`db-tab ${group === g.id ? "active" : ""}`}
                aria-pressed={group === g.id}
                title={g.hint}
                onClick={() => setGroup(group === g.id ? "" : g.id)}
              >
                {g.label} ({count})
              </button>
            );
          })}
        </div>
        {shownGroup && <p className="hint perm-hint">{shownGroup.hint}</p>}
        <div className="perm-toolbar">
          <input
            type="search"
            placeholder="Search apps…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label="Search installed apps"
          />
          {waiting.length > 0 && (
            <button
              type="button"
              className={sure ? "danger small" : "primary small"}
              disabled={busy !== null || loading}
              onClick={() => void setAll(waiting.map((a) => a.name), true)}
            >
              {busy === "all" ? "Allowing…" : sure ? `Yes, allow these ${waiting.length}` : `Allow all (${waiting.length})`}
            </button>
          )}
          {waiting.length === 0 && allowed.length > 0 && (
            <button
              type="button"
              className="danger small"
              disabled={busy !== null || loading}
              onClick={() => void setAll(allowed.map((a) => a.name), false)}
            >
              {busy === "all" ? "Working…" : sure ? `Yes, take back ${allowed.length}` : `Revoke all (${allowed.length})`}
            </button>
          )}
          {sure && (
            <button type="button" className="ghost small" onClick={() => setSure(false)}>
              Cancel
            </button>
          )}
          <div className="perm-filters" role="group" aria-label="Filter">
            <button type="button" className={filter === "all" ? "primary small" : "ghost small"} onClick={() => setFilter("all")}>
              All
            </button>
            <button
              type="button"
              className={filter === "granted" ? "primary small" : "ghost small"}
              onClick={() => setFilter("granted")}
            >
              Granted
            </button>
            <button
              type="button"
              className={filter === "denied" ? "primary small" : "ghost small"}
              onClick={() => setFilter("denied")}
            >
              Not allowed
            </button>
          </div>
          <button type="button" className="ghost small" onClick={() => void load()} disabled={loading}>
            Refresh
          </button>
        </div>

        {note && (
          <p className="hint perm-hint" role="status">
            {note}
          </p>
        )}
        {loading ? (
          <p className="muted">Reading Start menu…</p>
        ) : visible.length === 0 ? (
          <p className="muted">No apps match.</p>
        ) : (
          sections.map((g) => (
            <div key={g.id} className="perm-group">
              {!group && (
                <h3>
                  {g.label} <span className="badge">{g.apps.length}</span>
                </h3>
              )}
              <ul className="perm-app-list">
                {g.apps.map((a) => (
                  <li key={a.name} className={a.granted ? "granted" : ""}>
                    <div className="perm-app-meta">
                      <strong>{a.name}</strong>
                      <span className="muted">
                        {a.granted
                          ? `Granted${a.granted_at ? ` · ${new Date(a.granted_at * 1000).toLocaleString()}` : ""}`
                          : a.missing
                            ? "Granted earlier · app missing from Start menu"
                            : "Not allowed"}
                      </span>
                    </div>
                    {a.granted ? (
                      <button
                        type="button"
                        className="ghost small"
                        disabled={busy === a.name}
                        onClick={() => void revoke(a.name)}
                      >
                        Revoke
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="primary small"
                        disabled={busy === a.name}
                        onClick={() => void grant(a.name)}
                      >
                        Grant
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))
        )}
      </section>
    </div>
  );
}
