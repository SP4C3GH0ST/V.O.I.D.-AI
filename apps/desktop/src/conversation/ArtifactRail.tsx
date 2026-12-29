import { useEffect, useMemo, useRef, useState } from "react";
import type { ToolStep } from "../chat";
import { ArtifactView } from "./Artifact";
import { useChatPermissions } from "./ChatPermissions";

/** Office docs may auto-open when remembered. Code and pages stay inside VOID. */
const AUTO_OPEN_OK = /\.(xlsx|docx|pptx)$/i;

/** Right-hand stage, like the brain panel: rendered files, not a code dump in chat. */
export function ArtifactRail({
  steps,
  onOpenCode,
}: {
  steps: readonly ToolStep[];
  onOpenCode?: (path: string) => void;
}) {
  const files = steps.filter((s) => s.file && !s.image);
  const unique = useMemo(() => {
    const seen = new Set<string>();
    return files.filter((s) => {
      const key = s.file!.path;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }, [files]);
  const perms = useChatPermissions();
  const opened = useRef(new Set<string>());
  const [active, setActive] = useState<string | null>(null);

  const paths = unique.map((s) => s.file!.path).join("\0");
  useEffect(() => {
    if (!perms.autoOpenFiles || !paths) return;
    for (const path of paths.split("\0")) {
      if (opened.current.has(path)) continue;
      if (!AUTO_OPEN_OK.test(path)) continue;
      opened.current.add(path);
      void window.void.openFile(path);
    }
  }, [paths, perms.autoOpenFiles]);

  useEffect(() => {
    const last = unique.at(-1)?.file?.path ?? null;
    if (last && last !== active && !unique.some((s) => s.file?.path === active)) setActive(last);
    if (last && !active) setActive(last);
  }, [unique, active]);

  const current = unique.find((s) => s.file?.path === active) ?? unique.at(-1);

  return (
    <aside className={`artifact-rail${unique.length === 0 ? " empty" : ""}`} aria-label="Artifacts">
      <header className="artifact-rail-head">
        <h2>Artifacts</h2>
        <span className="muted">{unique.length || "—"}</span>
      </header>
      {unique.length > 1 && (
        <div className="artifact-tabs" role="tablist">
          {unique.map((s) => (
            <button
              key={s.file!.path}
              type="button"
              role="tab"
              aria-selected={s.file!.path === current?.file?.path}
              className={s.file!.path === current?.file?.path ? "on" : ""}
              onClick={() => setActive(s.file!.path)}
            >
              {s.file!.name}
            </button>
          ))}
        </div>
      )}
      {current?.file ? (
        <ArtifactView path={current.file.path} name={current.file.name} onOpenCode={onOpenCode} />
      ) : (
        <p className="muted artifact-rail-empty">
          Pages, docs, sheets, and slides VOID makes show up here, rendered in the app.
        </p>
      )}
    </aside>
  );
}
