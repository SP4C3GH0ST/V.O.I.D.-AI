import { Pencil, Pin, PinOff, Search, SquarePen, Trash2 } from "lucide-react";
import { useState, type RefObject } from "react";
import type { Conversation } from "@void/contracts";
import { MAX_QUERY_CHARS, MAX_TITLE_CHARS } from "../../electron/bridge";
import { groupConversations, titleOf } from "./groups";

interface Props {
  conversations: readonly Conversation[];
  selected: string | null;
  running: ReadonlySet<string>;
  unread: ReadonlySet<string>;
  query: string;
  setQuery: (q: string) => void;
  searchRef: RefObject<HTMLInputElement | null>;
  onNew: () => void;
  onSelect: (id: string) => void;
  onRename: (id: string, title: string) => void;
  onPin: (id: string, pinned: boolean) => void;
  onDelete: (id: string) => void;
  onResizeStart?: (e: import("react").PointerEvent<HTMLElement>) => void;
}

export function Sidebar(p: Props) {
  const [editing, setEditing] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null);
  const groups = groupConversations(p.conversations, new Date());

  return (
    <aside className="conversations-pane" aria-label="Conversations">
      <button type="button" className="new-chat" aria-label="New conversation" title="New conversation (Ctrl+N)" onClick={p.onNew}>
        <SquarePen size={16} aria-hidden />
        New chat
        <kbd aria-hidden>Ctrl N</kbd>
      </button>
      <div className="search">
        <Search size={15} aria-hidden />
        <input
          ref={p.searchRef}
          type="search"
          aria-label="Search chats"
          placeholder="Search chats"
          title="Search titles and messages (Ctrl+K)"
          maxLength={MAX_QUERY_CHARS}
          value={p.query}
          onChange={(e) => p.setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") p.setQuery("");
          }}
        />
      </div>
      <nav className="conversations" aria-label="Chats">
        {groups.map((g) => (
          <section key={g.label}>
            <h2>{g.label}</h2>
            {g.items.map((c) => {
              const title = titleOf(c);
              if (editing === c.id) {
                return (
                  <RenameField
                    key={c.id}
                    title={title}
                    onDone={(next) => {
                      setEditing(null);
                      if (next && next !== title) p.onRename(c.id, next);
                    }}
                  />
                );
              }
              if (confirming === c.id) {
                return (
                  <div
                    key={c.id}
                    className="confirm"
                    role="group"
                    aria-label={`Delete ${title}?`}
                    onKeyDown={(e) => {
                      if (e.key === "Escape") setConfirming(null);
                    }}
                  >
                    <span>Delete this chat from V.O.I.D.?</span>
                    <div>
                      <button type="button" className="danger small" autoFocus onClick={() => { setConfirming(null); p.onDelete(c.id); }}>
                        Delete
                      </button>
                      <button type="button" className="ghost small" onClick={() => setConfirming(null)}>
                        Cancel
                      </button>
                    </div>
                  </div>
                );
              }
              const pinned = c.pinned ?? false;
              return (
                <div key={c.id} className={c.id === p.selected ? "conversation-row active" : "conversation-row"}>
                  <button
                    type="button"
                    className="conversation"
                    title={title}
                    aria-current={c.id === p.selected ? "true" : undefined}
                    onClick={() => p.onSelect(c.id)}
                    onDoubleClick={(e) => {
                      e.preventDefault();
                      p.onSelect(c.id);
                      setEditing(c.id);
                    }}
                  >
                    <span className="conversation-title">{title}</span>
                    {p.running.has(c.id) ? (
                      <span className="mark-running">
                        <span className="sr-only">replying</span>
                      </span>
                    ) : p.unread.has(c.id) ? (
                      <span className="mark-unread">
                        <span className="sr-only">new reply</span>
                      </span>
                    ) : null}
                  </button>
                  <div className="row-tools">
                    <button type="button" className="icon-btn" aria-label={`${pinned ? "Unpin" : "Pin"} ${title}`} title={pinned ? "Unpin" : "Pin"} onClick={() => p.onPin(c.id, !pinned)}>
                      {pinned ? <PinOff size={14} aria-hidden /> : <Pin size={14} aria-hidden />}
                    </button>
                    <button type="button" className="icon-btn" aria-label={`Rename ${title}`} title="Rename" onClick={() => setEditing(c.id)}>
                      <Pencil size={14} aria-hidden />
                    </button>
                    <button type="button" className="icon-btn" aria-label={`Delete ${title}`} title="Delete" onClick={() => setConfirming(c.id)}>
                      <Trash2 size={14} aria-hidden />
                    </button>
                  </div>
                </div>
              );
            })}
          </section>
        ))}
        {groups.length === 0 && <p className="muted list-empty">{p.query.trim() ? "No chats match." : "Your chats will appear here."}</p>}
      </nav>
      {p.onResizeStart && (
        <div
          className="pane-resizer"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize chat history"
          onPointerDown={p.onResizeStart}
        />
      )}
    </aside>
  );
}

export function RenameField({ title, onDone }: { title: string; onDone: (next: string | null) => void }) {
  const [value, setValue] = useState(title);
  return (
    <input
      className="rename"
      aria-label="Chat title"
      autoFocus
      maxLength={MAX_TITLE_CHARS}
      value={value}
      onFocus={(e) => e.target.select()}
      onChange={(e) => setValue(e.target.value)}
      onBlur={() => onDone(value.trim())}
      onKeyDown={(e) => {
        if (e.key === "Enter") onDone(value.trim());
        if (e.key === "Escape") onDone(null);
      }}
    />
  );
}
