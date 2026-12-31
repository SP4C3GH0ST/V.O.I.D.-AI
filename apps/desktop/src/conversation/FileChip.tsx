import {
  AppWindow,
  ExternalLink,
  FileCode2,
  FileImage,
  FileSpreadsheet,
  FileText,
  FileVideo,
  FolderOpen,
  Presentation,
  type LucideIcon,
} from "lucide-react";
import { useContext, useState } from "react";
import { openIn, PaneContext } from "../artifacts";

const KINDS: readonly [RegExp, LucideIcon, string][] = [
  [/\.docx?$/i, FileText, "Word document"],
  [/\.xlsx?$/i, FileSpreadsheet, "Spreadsheet"],
  [/\.csv$/i, FileSpreadsheet, "Table"],
  [/\.pptx?$/i, Presentation, "Presentation"],
  [/\.pdf$/i, FileText, "PDF"],
  [/\.html?$/i, AppWindow, "Artifact"],
  [/\.(png|jpe?g|webp|gif|svg)$/i, FileImage, "Picture"],
  [/\.(mp4|webm)$/i, FileVideo, "Video"],
  [/\.(txt|md)$/i, FileText, "Note"],
];
const SOURCE = /\.(html?|css|m?jsx?|tsx?|py|json|svg|md|txt|csv|xml|ya?ml|toml|sh|ps1|sql|java|c|cpp|cs|go|rs|php|rb)$/i;

/** Name, icon and plain word for a file, from its ending. `code`: it can be edited in Code. */
export function fileKind(path: string): { name: string; Icon: LucideIcon; kind: string; code: boolean } {
  const name = path.split(/[/\\]/).pop() || path;
  const [, Icon, kind] = KINDS.find(([ending]) => ending.test(name)) ?? [null, FileCode2, "File"];
  return { name, Icon, kind, code: SOURCE.test(name) };
}

/** A file V.O.I.D. made, as a small card: a click shows it beside the chat. */
export function FileChip({ path, name, location }: { path: string; name?: string; location?: string }) {
  const pane = useContext(PaneContext);
  const [note, setNote] = useState<string | null>(null);
  const { name: own, Icon, kind } = fileKind(path);
  const label = name || own;
  const act = (what: Promise<{ ok: true } | { ok: false; error: string }>) => {
    setNote(null);
    void what.then((r) => setNote(r.ok ? null : r.error));
  };
  return (
    <div className="file-chip">
      <button type="button" className="file-chip-open" aria-label={`Show ${label}`} title={location || path} onClick={() => openIn(pane, path)}>
        <Icon size={18} aria-hidden />
        <span className="file-chip-text">
          <strong>{label}</strong>
          <span className="muted" role={note ? "alert" : undefined}>
            {note ?? kind}
          </span>
        </span>
        <span className="file-chip-do" aria-hidden>
          View
        </span>
      </button>
      <button type="button" className="icon-btn" aria-label={`Open ${label} in its own app`} title="Open in its own app" onClick={() => act(window.void.openFile(path))}>
        <ExternalLink size={15} aria-hidden />
      </button>
      <button type="button" className="icon-btn" aria-label={`Show ${label} in its folder`} title="Show in folder" onClick={() => act(window.void.revealFile(path))}>
        <FolderOpen size={15} aria-hidden />
      </button>
    </div>
  );
}
