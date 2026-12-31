import { FileCode2, FolderOpen, FolderPlus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { CodeFolder, CodeKind, CodeMade } from "../../electron/bridge";
import { useStore } from "../store";
import { Mark } from "./Mark";
import { code, fileName } from "./state";
import * as bench from "./workbench";

const KINDS: readonly { id: CodeKind; label: string; hint: string }[] = [
  { id: "web", label: "Web page", hint: "HTML, CSS and JavaScript" },
  { id: "python", label: "Python", hint: "One program to start from" },
  { id: "node", label: "Node.js", hint: "package.json and index.js" },
  { id: "empty", label: "Empty", hint: "V.O.I.D. or you fill it" },
];

function ago(ms: number): string {
  const minutes = Math.max(0, Math.round((Date.now() - ms) / 60_000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

/** Shown while no folder is open. */
export function Welcome() {
  const [recent, setRecent] = useState<readonly CodeFolder[]>([]);
  const [made, setMade] = useState<readonly CodeMade[]>([]);
  useEffect(() => {
    let current = true;
    void window.void.code.recent().then((r) => current && r.ok && setRecent(r.value));
    void window.void.code.made().then((r) => current && r.ok && setMade(r.value));
    return () => {
      current = false;
    };
  }, []);
  return (
    <div className="welcome">
      <div className="welcome-in">
        <h1>Code</h1>
        <p className="muted">Open something to work on, or start new. V.O.I.D. sees the file in front of you and suggests changes you accept or reject.</p>
        <div className="welcome-ways">
          <button type="button" onClick={() => void bench.openFolder()}>
            <FolderOpen size={18} aria-hidden />
            <strong>Open folder</strong>
            <span>Any folder on this PC</span>
          </button>
          <button type="button" onClick={() => bench.set({ asking: "project" })}>
            <FolderPlus size={18} aria-hidden />
            <strong>New project</strong>
            <span>Web page, Python, Node or empty</span>
          </button>
          <button type="button" onClick={() => void bench.pickFile()}>
            <FileCode2 size={18} aria-hidden />
            <strong>Open file</strong>
            <span>With the folder it is in</span>
          </button>
        </div>
        <div className="welcome-lists">
          {recent.length > 0 && (
            <section>
              <h2>Folders</h2>
              <ul>
                {recent.slice(0, 7).map((f) => (
                  <li key={f.id}>
                    <button type="button" title={f.path} onClick={() => void bench.openFolder(f.id)}>
                      <FolderOpen size={14} aria-hidden />
                      <strong>{f.name}</strong>
                      <span>{f.path}</span>
                    </button>
                    <button type="button" className="icon-btn" title="Take it off this list" aria-label={`Take ${f.name} off this list`} onClick={() => void window.void.code.forget(f.id).then((r) => r.ok && setRecent(r.value))}>
                      <X size={13} aria-hidden />
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {made.length > 0 && (
            <section>
              <h2>Made by V.O.I.D.</h2>
              <ul>
                {made.slice(0, 7).map((m) => (
                  <li key={m.path}>
                    <button type="button" title={m.path} onClick={() => void bench.openMade(m.path)}>
                      <Mark path={m.path} />
                      <strong>{fileName(m.path)}</strong>
                      <span>{ago(m.changed)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}

/** A name and a kind; the folder is made in V.O.I.D.'s workspace. */
export function NewProject() {
  const { note } = useStore(code);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<CodeKind>("web");
  const box = useRef<HTMLFormElement>(null);
  const close = () => bench.set({ asking: null, note: null });
  return (
    <div className="picker-back" onPointerDown={(e) => e.target === e.currentTarget && close()}>
      <form
        ref={box}
        className="new-project"
        role="dialog"
        aria-label="New project"
        onKeyDown={(e) => e.key === "Escape" && close()}
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) void bench.createProject(name.trim(), kind);
        }}
      >
        <h2>New project</h2>
        <label>
          Name
          <input autoFocus value={name} maxLength={60} placeholder="My project" spellCheck={false} onChange={(e) => setName(e.target.value)} />
        </label>
        <fieldset>
          <legend>Start with</legend>
          {KINDS.map((k) => (
            <label key={k.id} className={kind === k.id ? "on" : undefined}>
              <input type="radio" name="kind" className="sr-only" checked={kind === k.id} onChange={() => setKind(k.id)} />
              <strong>{k.label}</strong>
              <span>{k.hint}</span>
            </label>
          ))}
        </fieldset>
        {note?.bad && (
          <p className="bad" role="alert">
            {note.text}
          </p>
        )}
        <div className="new-project-acts">
          <button type="button" className="ghost" onClick={close}>
            Cancel
          </button>
          <button type="submit" className="primary" disabled={!name.trim()}>
            Create
          </button>
        </div>
      </form>
    </div>
  );
}
