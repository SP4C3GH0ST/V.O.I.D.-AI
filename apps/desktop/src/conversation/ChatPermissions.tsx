import { ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState } from "react";

const KEY = "void.chat.permissions.v1";

export interface ChatPermissions {
  /** Newly created Office files (.xlsx/.docx) may open in the native app without asking again. Code/notes never auto-open. */
  autoOpenFiles: boolean;
  /** Remember project / agent / workflow actions after Allow once. */
  rememberProjectActions: boolean;
  /** VOID may read workspace files for the current project without re-asking. */
  allowFileAccess: boolean;
  /** VOID may use system tools (apps, shell-scoped actions) after Allow once. */
  allowSystemAccess: boolean;
  /** Inline previews of documents in the Artifacts tile. */
  allowPreviews: boolean;
}

const DEFAULTS: ChatPermissions = {
  autoOpenFiles: false,
  rememberProjectActions: false,
  allowFileAccess: false,
  allowSystemAccess: false,
  allowPreviews: true,
};

function load(): ChatPermissions {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? "null") as Partial<ChatPermissions> | null;
    return {
      autoOpenFiles: raw?.autoOpenFiles === true,
      rememberProjectActions: raw?.rememberProjectActions === true,
      allowFileAccess: raw?.allowFileAccess === true,
      allowSystemAccess: raw?.allowSystemAccess === true,
      allowPreviews: raw?.allowPreviews !== false,
    };
  } catch {
    return DEFAULTS;
  }
}

function save(next: ChatPermissions) {
  localStorage.setItem(KEY, JSON.stringify(next));
  dispatchEvent(new CustomEvent("void-chat-permissions", { detail: next }));
}

/** What chat may do without asking again: a small menu in the message box. */
export function ChatPermissionsMenu() {
  const perms = useChatPermissions();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    addEventListener("mousedown", onDoc);
    addEventListener("keydown", onKey);
    return () => {
      removeEventListener("mousedown", onDoc);
      removeEventListener("keydown", onKey);
    };
  }, [open]);

  const patch = useCallback((partial: Partial<ChatPermissions>) => {
    save({ ...load(), ...partial });
  }, []);

  return (
    <div className="chat-perms" ref={root}>
      <button
        type="button"
        className={open ? "icon-btn on" : "icon-btn"}
        aria-label="Chat permissions"
        title="What chat may do without asking"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((v) => !v)}
      >
        <ShieldCheck size={16} aria-hidden />
      </button>
      {open && (
        <div id={panelId} className="chat-perms-panel" role="group" aria-label="Chat permissions">
          <label className="check">
            <input type="checkbox" checked={perms.autoOpenFiles} onChange={(e) => patch({ autoOpenFiles: e.target.checked })} />
            Auto-open new files
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={perms.rememberProjectActions}
              onChange={(e) => patch({ rememberProjectActions: e.target.checked })}
            />
            Remember project / agent actions
          </label>
          <label className="check">
            <input type="checkbox" checked={perms.allowFileAccess} onChange={(e) => patch({ allowFileAccess: e.target.checked })} />
            Allow file access (workspace)
          </label>
          <label className="check">
            <input type="checkbox" checked={perms.allowSystemAccess} onChange={(e) => patch({ allowSystemAccess: e.target.checked })} />
            Allow system / app actions
          </label>
          <label className="check">
            <input type="checkbox" checked={perms.allowPreviews} onChange={(e) => patch({ allowPreviews: e.target.checked })} />
            Allow artifact previews
          </label>
          <span className="muted chat-perms-hint">
            Approvals appear in chat (Allow / Always allow / Deny). These checkboxes remember. Voice never grants alone.
          </span>
        </div>
      )}
    </div>
  );
}

export function useChatPermissions(): ChatPermissions {
  const [perms, setPerms] = useState(load);
  useEffect(() => {
    const sync = () => setPerms(load());
    const onStorage = (e: StorageEvent) => {
      if (e.key === KEY) sync();
    };
    addEventListener("storage", onStorage);
    addEventListener("void-chat-permissions", sync);
    return () => {
      removeEventListener("storage", onStorage);
      removeEventListener("void-chat-permissions", sync);
    };
  }, []);
  return perms;
}

export function grantPermission(key: keyof ChatPermissions) {
  const cur = load();
  save({ ...cur, [key]: true });
}
