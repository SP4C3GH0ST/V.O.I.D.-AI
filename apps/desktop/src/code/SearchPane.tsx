import { CaseSensitive } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { CodeHit } from "../../electron/bridge";
import { useStore } from "../store";
import { Mark } from "./Mark";
import { code } from "./state";
import * as bench from "./workbench";

const WAIT_MS = 220;

/** Finds words in all files of the open folder. */
export function SearchPane() {
  const { folder } = useStore(code);
  const [query, setQuery] = useState("");
  const [exact, setExact] = useState(false);
  const [hits, setHits] = useState<readonly CodeHit[] | null>(null);
  const id = folder?.id;
  useEffect(() => {
    if (!query.trim()) return setHits(null);
    let current = true;
    const timer = setTimeout(() => {
      void bench.search(query, exact).then((found) => {
        if (current) setHits(found);
      });
    }, WAIT_MS);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [query, exact, id]);
  const files = useMemo(() => {
    const by = new Map<string, CodeHit[]>();
    for (const hit of hits ?? []) by.set(hit.path, [...(by.get(hit.path) ?? []), hit]);
    return [...by];
  }, [hits]);
  return (
    <div className="find">
      <div className="find-field">
        <input autoFocus value={query} placeholder="Find in all files" aria-label="Find in all files" spellCheck={false} maxLength={200} onChange={(e) => setQuery(e.target.value)} />
        <button type="button" className={exact ? "icon-btn on" : "icon-btn"} aria-pressed={exact} title="Capital letters must match" aria-label="Capital letters must match" onClick={() => setExact((x) => !x)}>
          <CaseSensitive size={16} aria-hidden />
        </button>
      </div>
      {hits && (
        <p className="find-count" role="status">
          {hits.length === 0 ? "Nothing found." : `${hits.length}${hits.length >= 400 ? "+" : ""} in ${files.length} ${files.length === 1 ? "file" : "files"}`}
        </p>
      )}
      <div className="find-list">
        {files.map(([path, found]) => (
          <section key={path}>
            <button type="button" className="find-file" title={path} onClick={() => void bench.openFile(path)}>
              <Mark path={path} />
              <span>{path}</span>
              <b>{found.length}</b>
            </button>
            {found.slice(0, 40).map((h) => (
              <button key={`${h.line}:${h.column}`} type="button" className="find-hit" onClick={() => void bench.openFile(path, { line: h.line, column: h.column })}>
                <span>{h.line}</span>
                <code>
                  {h.text.slice(0, h.at).trimStart()}
                  <mark>{h.text.slice(h.at, h.at + query.length)}</mark>
                  {h.text.slice(h.at + query.length)}
                </code>
              </button>
            ))}
          </section>
        ))}
      </div>
    </div>
  );
}
