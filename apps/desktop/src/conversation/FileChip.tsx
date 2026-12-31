import { FileCode2, FileImage, FileSpreadsheet, FileText, FolderOpen, Presentation, type LucideIcon } from "lucide-react";
import { useState } from "react";

const KINDS: readonly [RegExp, LucideIcon, string][] = [
  [/\.docx?$/i, FileText, "Word document"],
  [/\.xlsx?$/i, FileSpreadsheet, "Spreadsheet"],
  [/\.csv$/i, FileSpreadsheet, "Table"],
  [/\.pptx?$/i, Presentation, "Presentation"],
  [/\.pdf$/i, FileText, "PDF"],
  [/\.html?$/i, FileCode2, "Page"],
  [/\.(png|jpe?g|webp|gif)$/i, FileImage, "Picture"],
  [/\.(txt|md)$/i, FileText, "Note"],
];

/** A file V.O.I.D. made, as a small card in the chat: open it, or show it in its folder. */
export function FileChip({ path, name, location }: { path: string; name?: string; location?: string }) {
  const [note, setNote] = useState<string | null>(null);
  const label = name || path.split(/[/\\]/).pop() || path;
  const [, Icon, kind] = KINDS.find(([ending]) => ending.test(label)) ?? [null, FileCode2, "File"];
  const open = () => {
    setNote(null);
    void window.void.openFile(path).then((r) => {
      if (!r.ok) setNote(r.error);
      else if (!r.value.opened) setNote("No window was seen");
    });
  };
  const reveal = () => {
    void window.void.revealFile(path).then((r) => setNote(r.ok ? null : r.error));
  };
  return (
    <div className="file-chip">
      <button type="button" className="file-chip-open" aria-label={`Open ${label}`} title={location || path} onClick={open}>
        <Icon size={18} aria-hidden />
        <span className="file-chip-text">
          <strong>{label}</strong>
          <span className="muted" role={note ? "alert" : undefined}>
            {note ?? kind}
          </span>
        </span>
        <span className="file-chip-do" aria-hidden>
          Open
        </span>
      </button>
      <button type="button" className="icon-btn" aria-label={`Show ${label} in its folder`} title="Show in folder" onClick={reveal}>
        <FolderOpen size={15} aria-hidden />
      </button>
    </div>
  );
}
