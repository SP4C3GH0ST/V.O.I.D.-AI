import { useEffect, useRef } from "react";
import type { ToolStep } from "../chat";
import { ArtifactCard } from "./Artifact";
import { useChatPermissions } from "./ChatPermissions";

/** Separate chat-window tile (like brain / person): every file from this chat, never auto-opened unless remembered. */
export function ArtifactRail({ steps }: { steps: readonly ToolStep[] }) {
  const files = steps.filter((s) => s.file && !s.image);
  const seen = new Set<string>();
  const unique = files.filter((s) => {
    const key = s.file!.path;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  const perms = useChatPermissions();
  const opened = useRef(new Set<string>());

  const paths = unique.map((s) => s.file!.path).join("\0");
  useEffect(() => {
    if (!perms.autoOpenFiles || !paths) return;
    for (const path of paths.split("\0")) {
      if (opened.current.has(path)) continue;
      opened.current.add(path);
      void window.void.openFile(path);
    }
  }, [paths, perms.autoOpenFiles]);

  return (
    <aside className={`artifact-rail${unique.length === 0 ? " empty" : ""}`} aria-label="Artifacts">
      <header className="artifact-rail-head">
        <h2>Artifacts</h2>
        <span className="muted">{unique.length || "—"}</span>
      </header>
      {unique.length === 0 ? (
        <p className="muted artifact-rail-empty">
          Files VOID makes show up here. Open, Folder, Expand, or Download link — nothing opens by itself unless you Allow &amp; remember.
        </p>
      ) : (
        <div className="artifact-rail-list">
          {unique.map((s) => (
            <ArtifactCard key={s.id} path={s.file!.path} location={s.file!.location} name={s.file!.name} />
          ))}
        </div>
      )}
    </aside>
  );
}
