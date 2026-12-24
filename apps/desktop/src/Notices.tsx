import { Bell, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { NoticeTextOut } from "@void/contracts";
import type { VoidState } from "./useVoid";

const SHOWN = 3;

/** Notifications that came in while V.O.I.D. is open. Only the app is named until the owner opens one. */
export function Notices({ state }: { state: VoidState }) {
  const list = state.companion?.notices;
  const [hidden, setHidden] = useState<ReadonlySet<number>>(new Set());
  const [open, setOpen] = useState<Record<number, NoticeTextOut | string>>({});
  // What was there before this window opened is not news.
  const before = useRef<ReadonlySet<number> | null>(null);
  useEffect(() => {
    if (list && before.current === null) before.current = new Set(list.map((n) => n.id));
  }, [list]);

  const fresh = (list ?? []).filter((n) => before.current !== null && !before.current.has(n.id) && !hidden.has(n.id));
  if (fresh.length === 0) return null;
  const show = async (id: number) => {
    const r = await window.void.revealNotice(id);
    setOpen((o) => ({ ...o, [id]: r.ok ? r.value : r.error }));
  };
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
                <button type="button" className="ghost small" onClick={() => void show(n.id)}>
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
            <button type="button" className="icon-btn" aria-label={`Hide notification from ${n.app}`} onClick={() => setHidden((h) => new Set(h).add(n.id))}>
              <X size={14} aria-hidden />
            </button>
          </div>
        );
      })}
      {fresh.length > SHOWN && <p className="muted">and {fresh.length - SHOWN} more</p>}
    </section>
  );
}
