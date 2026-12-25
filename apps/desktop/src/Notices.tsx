import { Bell, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { NoticeTextOut } from "@void/contracts";
import type { VoidState } from "./useVoid";

const SHOWN = 3;
const DISMISS_MS = 10_000;
const REVEALED_KEY = "void.notice.revealed";

type RevealedMap = Record<string, { title: string; text: string; app: string }>;

function loadRevealed(): RevealedMap {
  try {
    const raw = localStorage.getItem(REVEALED_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as RevealedMap;
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function saveRevealed(map: RevealedMap): void {
  try {
    localStorage.setItem(REVEALED_KEY, JSON.stringify(map));
  } catch {
    // Quota / private mode — toast + bell still work for this session.
  }
}

async function revealOne(
  id: number,
  setOpen: (fn: (o: Record<number, NoticeTextOut | string>) => Record<number, NoticeTextOut | string>) => void,
  setRevealed: (fn: (r: RevealedMap) => RevealedMap) => void,
): Promise<void> {
  const r = await window.void.revealNotice(id);
  if (!r.ok) {
    setOpen((o) => ({ ...o, [id]: r.error }));
    return;
  }
  const value = r.value;
  setOpen((o) => ({ ...o, [id]: value }));
  setRevealed((prev) => {
    const next = {
      ...prev,
      [String(id)]: { title: value.title, text: value.text, app: value.app },
    };
    saveRevealed(next);
    return next;
  });
}

/** Bottom-right toasts for new notices. Auto-dismiss after 10s. */
export function Notices({ state }: { state: VoidState }) {
  const list = state.companion?.notices;
  const [hidden, setHidden] = useState<ReadonlySet<number>>(new Set());
  const [open, setOpen] = useState<Record<number, NoticeTextOut | string>>({});
  const [, setRevealed] = useState<RevealedMap>(loadRevealed);
  const before = useRef<ReadonlySet<number> | null>(null);
  const timers = useRef<Map<number, number>>(new Map());

  useEffect(() => {
    if (list && before.current === null) before.current = new Set(list.map((n) => n.id));
  }, [list]);

  const fresh = (list ?? []).filter((n) => before.current !== null && !before.current.has(n.id) && !hidden.has(n.id));

  useEffect(() => {
    for (const n of fresh) {
      if (timers.current.has(n.id)) continue;
      const handle = window.setTimeout(() => {
        timers.current.delete(n.id);
        setHidden((h) => new Set(h).add(n.id));
      }, DISMISS_MS);
      timers.current.set(n.id, handle);
    }
    return () => {
      // Keep timers for still-visible cards; only clear on unmount.
    };
  }, [fresh]);

  useEffect(() => {
    return () => {
      for (const handle of timers.current.values()) window.clearTimeout(handle);
      timers.current.clear();
    };
  }, []);

  if (fresh.length === 0) return null;

  return (
    <section className="notices" aria-label="Notifications" data-testid="notices">
      {fresh.slice(0, SHOWN).map((n) => {
        const text = open[n.id];
        return (
          <div key={n.id} className="notice-card" role="status">
            <Bell size={15} aria-hidden />
            <div>
              <strong>{n.message ? `Message on ${n.app}` : `Notification from ${n.app}`}</strong>
              {text === undefined ? (
                <button type="button" className="ghost small" onClick={() => void revealOne(n.id, setOpen, setRevealed)}>
                  Show
                </button>
              ) : typeof text === "string" ? (
                <p className="muted">{text}</p>
              ) : (
                <p>
                  <b>{text.title}</b> {text.text}
                </p>
              )}
            </div>
            <button
              type="button"
              className="icon-btn"
              aria-label={`Hide notification from ${n.app}`}
              onClick={() => {
                const t = timers.current.get(n.id);
                if (t !== undefined) window.clearTimeout(t);
                timers.current.delete(n.id);
                setHidden((h) => new Set(h).add(n.id));
              }}
            >
              <X size={14} aria-hidden />
            </button>
          </div>
        );
      })}
      {fresh.length > SHOWN && <p className="muted">and {fresh.length - SHOWN} more</p>}
    </section>
  );
}

/** Top-bar bell: summary of recent notices (read vs unread). Not a chat. */
export function NoticeBell({ state }: { state: VoidState }) {
  const list = state.companion?.notices ?? [];
  const [panel, setPanel] = useState(false);
  const [open, setOpen] = useState<Record<number, NoticeTextOut | string>>({});
  const [revealed, setRevealed] = useState<RevealedMap>(loadRevealed);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!panel) return;
    const onDoc = (e: MouseEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setPanel(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [panel]);

  const unread = list.filter((n) => revealed[String(n.id)] === undefined && open[n.id] === undefined).length;

  return (
    <div className="notice-bell" ref={root}>
      <button
        type="button"
        className="notice-bell-btn"
        aria-label={unread > 0 ? `${unread} unread notifications` : "Notifications"}
        aria-expanded={panel}
        title="Notifications"
        onClick={() => setPanel((p) => !p)}
        data-testid="notice-bell"
      >
        <Bell size={16} strokeWidth={1.75} aria-hidden />
        {unread > 0 && <span className="notice-bell-dot" aria-hidden />}
      </button>
      {panel && (
        <div className="notice-bell-panel" role="dialog" aria-label="Notification summary">
          {list.length === 0 ? (
            <p className="muted">No notifications yet.</p>
          ) : (
            <ul>
              {list.map((n) => {
                const stored = revealed[String(n.id)];
                const live = open[n.id];
                const detail =
                  stored ?? (live && typeof live !== "string" ? { title: live.title, text: live.text, app: live.app } : null);
                return (
                  <li key={n.id}>
                    {detail ? (
                      <div>
                        <strong>VOID read · {detail.app}</strong>
                        <p>
                          {detail.title}
                          {detail.text ? ` — ${detail.text.slice(0, 120)}${detail.text.length > 120 ? "…" : ""}` : ""}
                        </p>
                      </div>
                    ) : (
                      <div>
                        <strong>Unread · {n.app}</strong>
                        <p className="muted">{n.message ? "Message waiting" : "Notification waiting"}</p>
                        <button type="button" className="ghost small" onClick={() => void revealOne(n.id, setOpen, setRevealed)}>
                          Show
                        </button>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
