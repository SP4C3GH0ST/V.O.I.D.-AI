import { Bell, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { NoticeTextOut } from "@void/contracts";
import { createIdStore, createStore, useStore } from "./store";
import { usePanel } from "./usePanel";
import type { VoidState } from "./useVoid";

const SHOWN = 3;
const DISMISS_MS = 10_000;

/** Which notifications were opened. Their words are kept in memory only, never on the disk. */
export const noticeSeen = createIdStore("void.notice.seen.v1");
const opened = createStore<Readonly<Record<number, NoticeTextOut | string>>>({});
try {
  localStorage.removeItem("void.notice.revealed");
} catch {
  // Nothing to tidy up.
}

async function reveal(id: number): Promise<void> {
  const r = await window.void.revealNotice(id);
  opened.set((o) => ({ ...o, [id]: r.ok ? r.value : r.error }));
  if (r.ok) noticeSeen.add([String(id)]);
}

/** Bottom-right toasts for new notices. Auto-dismiss after 10s. */
export function Notices({ state }: { state: VoidState }) {
  const list = state.companion?.notices;
  const [hidden, setHidden] = useState<ReadonlySet<number>>(new Set());
  const open = useStore(opened);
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
                <button type="button" className="ghost small" onClick={() => void reveal(n.id)}>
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

/** Top-bar bell: every notification Windows holds, by app. What one says is read only when it is opened. */
export function NoticeBell({ state }: { state: VoidState }) {
  const { root, open: shown, toggle } = usePanel("bell");
  const list = state.companion?.notices ?? [];
  const texts = useStore(opened);
  const seen = useStore(noticeSeen);
  const unread = list.filter((n) => !seen.has(String(n.id))).length;
  const [clearing, setClearing] = useState(false);

  const clear = async () => {
    setClearing(true);
    noticeSeen.add(list.map((n) => String(n.id)));
    await window.void.clearNotices();
    await state.refresh();
    setClearing(false);
  };

  return (
    <div className="notice-bell" ref={root}>
      <button
        type="button"
        className={shown ? "notice-bell-btn on" : "notice-bell-btn"}
        aria-label={unread > 0 ? `${unread} unread notifications` : "Notifications"}
        aria-expanded={shown}
        title="Notifications"
        onClick={toggle}
        data-testid="notice-bell"
      >
        <Bell size={16} strokeWidth={1.75} aria-hidden />
        {unread > 0 && <span className="notice-bell-dot" aria-hidden />}
      </button>
      {shown && (
        <div className="notice-bell-panel" role="dialog" aria-label="Notifications">
          <header className="panel-head">
            <strong>Notifications</strong>
            <button type="button" className="panel-act" disabled={list.length === 0 || clearing} onClick={() => void clear()}>
              Clear
            </button>
          </header>
          {list.length === 0 ? (
            <p className="panel-empty">No notifications.</p>
          ) : (
            <ul>
              {list.map((n) => {
                const text = texts[n.id];
                const fresh = !seen.has(String(n.id));
                return (
                  <li key={n.id} className={fresh ? "inbox-item fresh" : "inbox-item"}>
                    <Bell size={14} aria-hidden />
                    <div>
                      <strong>{n.app}</strong>
                      {text === undefined ? (
                        <p>
                          {n.message ? "Message" : "Notification"}
                          <time dateTime={new Date(n.at * 1000).toISOString()}>
                            {new Date(n.at * 1000).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" })}
                          </time>
                        </p>
                      ) : typeof text === "string" ? (
                        <p>{text}</p>
                      ) : (
                        <p className="notice-words">
                          <b>{text.title}</b> {text.text}
                        </p>
                      )}
                    </div>
                    {text === undefined && (
                      <button type="button" className="panel-act" aria-label={`Show the notification from ${n.app}`} onClick={() => void reveal(n.id)}>
                        Show
                      </button>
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
