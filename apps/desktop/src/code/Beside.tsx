import { History, SquarePen, X } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";
import { openMenuAt } from "../menu/ContextMenu";
import { usePaneWidth } from "../paneWidth";
import { useStore } from "../store";
import { activeTab, beside, code, cursor, fileName } from "./state";
import { selection } from "./workbench";

/** To the right of the code: the chat that knows the open file, or the persona. */
export function Beside({ title, chats, onPick, onNew, chat, persona }: {
  title: string;
  chats: readonly { id: string; title: string }[];
  onPick: (id: string) => void;
  onNew: () => void;
  chat: ReactNode;
  persona: ReactNode;
}) {
  const shown = useStore(beside);
  const size = usePaneWidth("void.code-chat-width.v1", 420, 340, 720, "left");
  if (shown === "none") return null;
  return (
    <aside className="code-beside" aria-label="Chat and persona" style={{ "--beside-w": `${size.width}px` } as CSSProperties}>
      <div className="pane-resizer left" role="separator" aria-orientation="vertical" aria-label="Resize the chat" onPointerDown={size.onResizeStart} />
      <header className="beside-bar">
        <div className="beside-tabs" role="tablist" aria-label="Chat or persona">
          <button type="button" role="tab" aria-selected={shown === "chat"} className={shown === "chat" ? "on" : undefined} onClick={() => beside.set("chat")}>
            Ask V.O.I.D.
          </button>
          <button type="button" role="tab" aria-selected={shown === "persona"} className={shown === "persona" ? "on" : undefined} onClick={() => beside.set("persona")}>
            Persona
          </button>
        </div>
        {shown === "chat" && (
          <>
            <button type="button" className="icon-btn" title="Earlier chats" aria-label="Earlier chats" aria-haspopup="menu" disabled={chats.length === 0}
              onClick={(e) => openMenuAt(e, chats.slice(0, 14).map((c) => ({ label: c.title, run: () => onPick(c.id) })), "Earlier chats")}>
              <History size={15} aria-hidden />
            </button>
            <button type="button" className="icon-btn" title="New chat" aria-label="New chat" onClick={onNew}>
              <SquarePen size={15} aria-hidden />
            </button>
          </>
        )}
        <button type="button" className="icon-btn" title="Hide (Ctrl+Alt+B)" aria-label="Hide the chat" onClick={() => beside.set("none")}>
          <X size={16} aria-hidden />
        </button>
      </header>
      {shown === "chat" ? (
        <>
          {title && <p className="beside-title" title={title}>{title}</p>}
          {chat}
        </>
      ) : (
        persona
      )}
    </aside>
  );
}

/** What V.O.I.D. sees of the editor with the next message. */
export function Sees() {
  const s = useStore(code);
  useStore(cursor);
  if (!s.folder) return null;
  const tab = activeTab(s);
  const lines = tab?.kind === "file" ? selection() : null;
  return (
    <p className="code-sees" title="V.O.I.D. sees this with your next message">
      Sees <strong>{tab ? fileName(tab.path) : s.folder.name}</strong>
      {lines && <> · {lines.from === lines.to ? `line ${lines.from}` : `lines ${lines.from}–${lines.to}`}</>}
    </p>
  );
}

const WITH_FILE = [
  "Explain what this file does, step by step.",
  "Find mistakes in this file and fix them.",
  "Suggest three improvements for this file and make the best one.",
] as const;
const FROM_NOTHING = [
  "Make a landing page for a small coffee shop with HTML, CSS and JavaScript.",
  "Make a snake game that runs in the browser.",
  "Write a Python program that sorts the files of a folder by type.",
] as const;

/** An empty chat beside the code. */
export function CodeStart({ onUse }: { onUse: (text: string) => void }) {
  const s = useStore(code);
  const tab = activeTab(s);
  return (
    <div className="code-start">
      <h2>{tab ? `Ask about ${fileName(tab.path)}` : "What are we making?"}</h2>
      <p className="muted">Changes come as suggestions. Nothing is written before you accept it.</p>
      <ul>
        {(tab ? WITH_FILE : FROM_NOTHING).map((text) => (
          <li key={text}>
            <button type="button" onClick={() => onUse(text)}>
              {text}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
