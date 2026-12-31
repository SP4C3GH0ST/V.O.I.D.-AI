import { FileDiff } from "lucide-react";
import { isValidElement, memo, useMemo, useSyncExternalStore, type ReactNode } from "react";
import ReactMarkdown, { type Components, type ExtraProps } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";
import { blockFile, filesIn, namesUp } from "../code/apply";
import { activeTab, code, fileName, workbench } from "../code/state";
import { proposeAll } from "../code/workbench";
import { useStore } from "../store";
import { CopyButton } from "./CopyButton";
import { blocksOf, settle } from "./trail";

function textOf(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return textOf(node.props.children);
  return "";
}

/** True while a folder is open in Code, where what V.O.I.D. writes can go into its files. */
function useCanApply(): boolean {
  const inCode = useStore(workbench) === "code";
  return useSyncExternalStore(code.subscribe, () => code.get().folder !== null && !code.get().folder?.readOnly) && inCode;
}

function CodeBlock({ children, node }: { children?: ReactNode } & ExtraProps) {
  const canApply = useCanApply();
  const front = useSyncExternalStore(code.subscribe, () => activeTab(code.get())?.path ?? null);
  const className = isValidElement<{ className?: string }>(children) ? (children.props.className ?? "") : "";
  const language = /language-([\w+#:./-]+)/.exec(className)?.[1] ?? "text";
  const inner = node?.children[0];
  const meta = inner?.type === "element" ? (inner.data as { meta?: string } | undefined)?.meta : undefined;
  const named = blockFile(language, meta ?? "");
  const text = () => textOf(children).replace(/\n$/, "");
  // Pieces without a name belong to the file that is open.
  const target = named ?? (/^<{5,} ?SEARCH/m.test(text()) ? front : null);
  return (
    <div className="code-block">
      <div className="code-head">
        <span title={named ?? undefined}>{named ? fileName(named) : language.split(":")[0]}</span>
        {canApply && target && (
          <button type="button" className="code-apply" title={`Show this as a change to ${target}`} onClick={() => void proposeAll([{ path: target, text: text() }])}>
            <FileDiff size={13} aria-hidden /> Review
          </button>
        )}
        <CopyButton text={text} label="Copy code" />
      </div>
      <pre tabIndex={0}>{children}</pre>
    </div>
  );
}

/** All files of one answer at once. */
function ApplyAll({ text }: { text: string }) {
  const canApply = useCanApply();
  const files = useMemo(() => filesIn(text), [text]);
  const count = new Set(files.map((f) => f.path)).size;
  if (!canApply || count < 2) return null;
  return (
    <button type="button" className="primary small apply-all" onClick={() => void proposeAll(files)}>
      <FileDiff size={14} aria-hidden /> Review all {count} files
    </button>
  );
}

const components: Components = {
  pre: CodeBlock,
  table: ({ children }) => (
    <div className="table-wrap" tabIndex={0}>
      <table>{children}</table>
    </div>
  ),
  // The main process opens https links in the browser and refuses everything else.
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noreferrer" title={href}>
      {children}
    </a>
  ),
  // Remote images would contact a server chosen by model output, so only their description is shown.
  img: ({ alt }) => <span className="muted">[image: {alt || "no description"}]</span>,
};

const Block = memo(function Block({ text }: { text: string }) {
  return (
    <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]} components={components}>
      {text}
    </ReactMarkdown>
  );
});

/** Model output. Raw HTML is not rendered (react-markdown's default). While it grows, only its last piece is redrawn. */
export const Markdown = memo(function Markdown({ text, live = false }: { text: string; live?: boolean }) {
  const blocks = useMemo(() => blocksOf(namesUp(text)), [text]);
  return (
    <div className={live ? "markdown live" : "markdown"}>
      {blocks.map((block, i) => (
        <Block key={i} text={live && i === blocks.length - 1 ? settle(block) : block} />
      ))}
      {!live && <ApplyAll text={text} />}
    </div>
  );
});
