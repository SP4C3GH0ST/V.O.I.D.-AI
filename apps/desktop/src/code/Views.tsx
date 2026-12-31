import { Check, ExternalLink, RefreshCw, Smartphone, X } from "lucide-react";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { Markdown } from "../conversation/Markdown";
import { openMenuAt } from "../menu/ContextMenu";
import { emitMenu } from "../menuBus";
import { useStore } from "../store";
import { isPage, isPicture, languageOf } from "./languages";
import type { monaco as Monaco } from "./monaco";
import { code, fileName, type Proposal } from "./state";
import * as bench from "./workbench";

/** The text of the file in front. One editor for all tabs; the files change inside it. */
export function EditorHost() {
  const place = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let gone = false;
    let end: (() => void) | null = null;
    if (place.current)
      void bench.attach(place.current).then((off) => {
        if (gone) off();
        else end = off;
      });
    return () => {
      gone = true;
      end?.();
    };
  }, []);
  const press = (key: "cut" | "copy" | "paste") => () => {
    bench.focusEditor();
    void window.void.press(key);
  };
  const menu = (e: MouseEvent) =>
    openMenuAt(
      e,
      [
        { label: "Change with V.O.I.D.…", keys: "Ctrl+K", run: () => bench.set({ asking: "change" }) },
        { label: "Ask V.O.I.D. about this", run: () => emitMenu("ask-code") },
        null,
        { label: "Cut", keys: "Ctrl+X", run: press("cut") },
        { label: "Copy", keys: "Ctrl+C", run: press("copy") },
        { label: "Paste", keys: "Ctrl+V", run: press("paste") },
        null,
        { label: "Go to definition", keys: "F12", run: () => bench.tell("editor.action.revealDefinition") },
        { label: "Find all uses", keys: "Shift+F12", run: () => bench.tell("editor.action.goToReferences") },
        { label: "Rename everywhere", keys: "F2", run: () => bench.tell("editor.action.rename") },
        { label: "Format file", keys: "Shift+Alt+F", run: () => bench.tell("editor.action.formatDocument") },
        null,
        { label: "Run file", keys: "F5", run: () => void bench.run() },
        { label: "All commands…", keys: "Ctrl+Shift+P", run: () => bench.set({ asking: "command" }) },
      ],
      "Editor",
    );
  return <div ref={place} className="editor-host" onContextMenu={menu} />;
}

const BESIDE_FROM = 860;

/** Old and new side by side. The new side can still be changed before it is taken. */
export function DiffView({ path, proposal }: { path: string; proposal: Proposal }) {
  const place = useRef<HTMLDivElement>(null);
  const made = useRef<Monaco.editor.IStandaloneDiffEditor | null>(null);
  const [count, setCount] = useState<{ more: number; less: number } | null>(null);
  const others = Object.keys(useStore(code).proposals).length;
  useEffect(() => {
    let gone = false;
    let end: (() => void) | null = null;
    void bench.editorCode().then((monaco) => {
      if (gone || !place.current) return;
      const language = languageOf(path).id;
      const old = monaco.editor.createModel(proposal.fresh ? "" : (bench.modelFor(path)?.getValue() ?? ""), language);
      const next = monaco.editor.createModel(proposal.text, language);
      const editor = monaco.editor.createDiffEditor(place.current, {
        automaticLayout: true,
        originalEditable: false,
        renderSideBySide: place.current.clientWidth >= BESIDE_FROM,
        renderSideBySideInlineBreakpoint: BESIDE_FROM,
        fontFamily: '"Cascadia Code", "JetBrains Mono", Consolas, monospace',
        fontSize: 13,
        lineHeight: 20,
        minimap: { enabled: false },
        scrollBeyondLastLine: false,
        contextmenu: false,
        renderOverviewRuler: false,
        hideUnchangedRegions: { enabled: true, contextLineCount: 4, minimumLineCount: 6 },
        wordWrap: code.get().wrap ? "on" : "off",
      });
      editor.setModel({ original: old, modified: next });
      made.current = editor;
      editor.onDidUpdateDiff(() => {
        const changes = editor.getLineChanges() ?? [];
        const lines = (from: number, to: number) => (to >= from && to > 0 ? to - from + 1 : 0);
        setCount({
          more: changes.reduce((n, c) => n + lines(c.modifiedStartLineNumber, c.modifiedEndLineNumber), 0),
          less: changes.reduce((n, c) => n + lines(c.originalStartLineNumber, c.originalEndLineNumber), 0),
        });
      });
      end = () => {
        made.current = null;
        editor.dispose();
        old.dispose();
        next.dispose();
      };
    });
    return () => {
      gone = true;
      end?.();
    };
  }, [path, proposal]);
  const text = () => made.current?.getModifiedEditor().getValue() ?? proposal.text;
  const take = () => void bench.take(path, text());
  return (
    <div
      className="file-diff"
      onKeyDown={(e) => {
        if (e.ctrlKey && e.key === "Enter") {
          e.preventDefault();
          e.stopPropagation();
          take();
        }
      }}
    >
      <div className="diff-bar">
        <span className="diff-what">{proposal.fresh ? `New file: ${path}` : `Suggested change to ${fileName(path)}`}</span>
        {count && (
          <span className="diff-count" aria-label={`${count.more} lines added, ${count.less} removed`}>
            <b className="more">+{count.more}</b> <b className="less">−{count.less}</b>
          </span>
        )}
        {proposal.note && <span className="diff-note">{proposal.note}</span>}
        <span className="diff-acts">
          <button type="button" className="ghost small" onClick={() => void bench.leaveProposal(path)}>
            <X size={13} aria-hidden /> Reject
          </button>
          {others > 1 && (
            <button type="button" className="ghost small" onClick={() => void bench.takeAll(path, text())}>
              <Check size={13} aria-hidden /> Accept all {others}
            </button>
          )}
          <button type="button" className="primary small" title="Accept (Ctrl+Enter)" onClick={take}>
            <Check size={13} aria-hidden /> Accept
          </button>
        </span>
      </div>
      <div ref={place} className="editor-host" />
    </div>
  );
}

/** The finished thing: a page that runs, a picture, a document with its real layout. */
export function Preview({ path }: { path: string }) {
  const { folder, rev } = useStore(code);
  const [again, setAgain] = useState(0);
  const [phone, setPhone] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const page = isPage(path);
  const local = page || isPicture(path);
  const words = !local && folder?.inWorkspace === null && /\.(md|markdown|csv)$/i.test(path);
  const id = folder?.id;
  useEffect(() => {
    if (!words || !id) return;
    const open = bench.modelFor(path)?.getValue();
    if (open !== undefined) return setText(open);
    void window.void.code.read(id, path).then((r) => setText(r.ok ? r.value.text : null));
  }, [words, id, path, rev, again]);
  if (!folder) return null;
  const version = `${rev}.${again}`;
  const where = path.split("/").map(encodeURIComponent).join("/");
  const src = local
    ? `void-artifact://code/${folder.id}/${where}?v=${version}`
    : `void-artifact://render/?path=${encodeURIComponent([folder.inWorkspace, path].filter(Boolean).join("/"))}&v=${version}`;
  return (
    <div className="file-view">
      <div className="view-bar">
        <span title={path}>{path}</span>
        {page && (
          <button type="button" className={phone ? "icon-btn on" : "icon-btn"} aria-pressed={phone} title="As wide as a phone" aria-label="As wide as a phone" onClick={() => setPhone((p) => !p)}>
            <Smartphone size={14} aria-hidden />
          </button>
        )}
        <button type="button" className="icon-btn" title="Load it again" aria-label="Load it again" onClick={() => setAgain((n) => n + 1)}>
          <RefreshCw size={14} aria-hidden />
        </button>
        <button type="button" className="icon-btn" title={page ? "Open in browser" : "Open in its own app"} aria-label={page ? "Open in browser" : "Open in its own app"} onClick={() => void bench.openOutside(path)}>
          <ExternalLink size={14} aria-hidden />
        </button>
      </div>
      <div className={phone ? "view-stage phone" : "view-stage"}>
        {isPicture(path) ? (
          <div className="view-picture">
            <img src={src} alt={fileName(path)} />
          </div>
        ) : words ? (
          <div className="view-words">{text !== null && <Markdown text={/\.csv$/i.test(path) ? `\`\`\`\n${text.slice(0, 200_000)}\n\`\`\`` : text} />}</div>
        ) : local || folder.inWorkspace !== null ? (
          // Its own program may run, but it cannot reach V.O.I.D., the PC or the internet.
          <iframe key={version} title={`Preview of ${fileName(path)}`} sandbox="allow-scripts allow-forms allow-modals allow-popups" src={src} />
        ) : (
          <div className="view-out">
            <p>{fileName(path)} opens in its own app.</p>
            <button type="button" className="primary" onClick={() => void bench.openOutside(path)}>
              <ExternalLink size={14} aria-hidden /> Open it
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
