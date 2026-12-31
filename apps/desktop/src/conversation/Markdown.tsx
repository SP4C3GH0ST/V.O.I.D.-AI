import { isValidElement, memo, useMemo, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";
import { CopyButton } from "./CopyButton";
import { blocksOf, settle } from "./trail";

function textOf(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return textOf(node.props.children);
  return "";
}

const components: Components = {
  pre({ children }) {
    const className = isValidElement<{ className?: string }>(children) ? (children.props.className ?? "") : "";
    const language = /language-([\w+#-]+)/.exec(className)?.[1] ?? "text";
    return (
      <div className="code-block">
        <div className="code-head">
          <span>{language}</span>
          <CopyButton text={() => textOf(children).replace(/\n$/, "")} label="Copy code" />
        </div>
        <pre tabIndex={0}>{children}</pre>
      </div>
    );
  },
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
  const blocks = useMemo(() => blocksOf(text), [text]);
  return (
    <div className={live ? "markdown live" : "markdown"}>
      {blocks.map((block, i) => (
        <Block key={i} text={live && i === blocks.length - 1 ? settle(block) : block} />
      ))}
    </div>
  );
});
