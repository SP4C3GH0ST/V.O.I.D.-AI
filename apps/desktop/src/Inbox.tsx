import { CalendarClock, CircleCheck, CirclePause, Mail, ShieldCheck, Sparkles, TriangleAlert, type LucideIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { fileKind } from "./conversation/FileChip";
import { inboxCleared, inboxItems, inboxRead, unreadCount, type InboxItem, type InboxKind } from "./unread";
import { overview } from "./overview";
import { panel } from "./panels";
import { useStore } from "./store";
import { usePanel } from "./usePanel";

const VERSION_KEY = "void.inbox.seen-version.v1";
const ICONS: Record<InboxKind, LucideIcon> = {
  approval: ShieldCheck,
  done: CircleCheck,
  failed: TriangleAlert,
  planned: CalendarClock,
  off: CirclePause,
  update: Sparkles,
};

/** The version that was installed when this PC last looked, if it was another one. */
function useUpdate(): { version: string; before: string } | null {
  const [update, setUpdate] = useState<{ version: string; before: string } | null>(null);
  useEffect(() => {
    void window.void.shellInfo().then((info) => {
      if (!info.ok) return;
      const before = localStorage.getItem(VERSION_KEY);
      if (!before) localStorage.setItem(VERSION_KEY, info.value.version);
      else if (before !== info.value.version) setUpdate({ version: info.value.version, before });
    });
  }, []);
  return update;
}

/** Finished tasks with their files, what waits for the owner, and what runs next. */
export function Inbox({ onOpenTasks, onOpenFile }: { onOpenTasks: () => void; onOpenFile: (path: string) => void }) {
  const { root, open, toggle } = usePanel("inbox");
  const all = useStore(overview);
  const read = useStore(inboxRead);
  const cleared = useStore(inboxCleared);
  const update = useUpdate();
  const items = useMemo(() => inboxItems(all, Date.now(), update).filter((i) => !cleared.has(i.id)), [all, cleared, update]);
  const unread = unreadCount(items, read, cleared);

  const visit = (item: InboxItem, path?: string) => {
    inboxRead.add([item.id]);
    panel.set(null);
    if (path) onOpenFile(path);
    else onOpenTasks();
  };
  // What still waits for a decision cannot be cleared away; it goes when it is decided.
  const clear = () => {
    const gone = items.filter((i) => i.kind !== "approval").map((i) => i.id);
    inboxCleared.add(gone);
    if (update) localStorage.setItem(VERSION_KEY, update.version);
  };

  return (
    <div className="notice-bell inbox" ref={root}>
      <button
        type="button"
        className={open ? "notice-bell-btn on" : "notice-bell-btn"}
        aria-label={unread > 0 ? `${unread} unread inbox items` : "Inbox"}
        aria-expanded={open}
        title="Inbox"
        data-testid="inbox"
        onClick={toggle}
      >
        <Mail size={16} strokeWidth={1.75} aria-hidden />
        {unread > 0 && <span className="notice-bell-dot" aria-hidden />}
      </button>
      {open && (
        <div className="notice-bell-panel inbox-panel" role="dialog" aria-label="Inbox">
          <header className="panel-head">
            <strong>Inbox</strong>
            <button type="button" className="panel-act" onClick={() => (panel.set(null), onOpenTasks())}>
              Open tasks
            </button>
            <button type="button" className="panel-act" disabled={items.every((i) => i.kind === "approval")} onClick={clear}>
              Clear
            </button>
          </header>
          {items.length === 0 ? (
            <p className="panel-empty">Nothing here. Finished and planned tasks show up in this list.</p>
          ) : (
            <ul>
              {items.map((item) => {
                const Icon = ICONS[item.kind];
                const fresh = item.important && !read.has(item.id);
                return (
                  <li key={item.id} className={fresh ? `inbox-item ${item.kind} fresh` : `inbox-item ${item.kind}`}>
                    <Icon size={15} aria-hidden />
                    <div>
                      <button type="button" className="inbox-title" onClick={() => visit(item, item.files[0])}>
                        {item.title}
                      </button>
                      <p>
                        {item.text}
                        {item.at && <time dateTime={item.at}>{new Date(item.at).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" })}</time>}
                      </p>
                      {item.files.length > 0 && (
                        <div className="inbox-files">
                          {item.files.map((path) => {
                            const { Icon: FileIcon, kind, name } = fileKind(path);
                            return (
                              <button key={path} type="button" title={name} onClick={() => visit(item, path)}>
                                <FileIcon size={13} aria-hidden /> {kind}
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>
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
