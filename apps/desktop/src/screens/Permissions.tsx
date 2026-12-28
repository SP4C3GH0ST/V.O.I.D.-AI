import { useCallback, useEffect, useMemo, useState } from "react";

type AccessApp = { name: string; granted: boolean; granted_at: number; missing?: boolean };
type Policy = {
  require_grant: boolean;
  focus_only_when_asked: boolean;
  never_interrupt_fullscreen: boolean;
};

/** Owner control plane for which installed apps VOID may launch. Default deny. */
export function Permissions() {
  const [apps, setApps] = useState<AccessApp[]>([]);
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
      if (filter === "granted" && !a.granted) return false;
      if (filter === "denied" && a.granted) return false;
      if (!needle) return true;
      return a.name.toLowerCase().includes(needle);
    });
  }, [apps, filter, q]);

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
        <div className="form-grid">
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
          voice — not a separate tool.
        </p>
      </section>

      <section className="card" aria-labelledby="perm-apps-h">
        <h2 id="perm-apps-h">Installed apps</h2>
        <div className="perm-toolbar">
          <input
            type="search"
            placeholder="Search apps…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label="Search installed apps"
          />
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

        {loading ? (
          <p className="muted">Reading Start menu…</p>
        ) : visible.length === 0 ? (
          <p className="muted">No apps match.</p>
        ) : (
          <ul className="perm-app-list">
            {visible.map((a) => (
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
        )}
      </section>
    </div>
  );
}
