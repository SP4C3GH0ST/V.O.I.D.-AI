import { useState } from "react";
import { emitMenu } from "./menuBus";

const MENUS: { id: string; label: string; items: { id: string; label: string }[] }[] = [
  {
    id: "file",
    label: "File",
    items: [
      { id: "new-file", label: "New File" },
      { id: "open-file", label: "Open File…" },
      { id: "attach-file", label: "Add File to Chat…" },
      { id: "new-folder", label: "New Folder" },
      { id: "save", label: "Save" },
      { id: "close", label: "Close Tab" },
      { id: "close-all", label: "Close All Tabs" },
    ],
  },
  {
    id: "edit",
    label: "Edit",
    items: [
      { id: "undo", label: "Undo" },
      { id: "redo", label: "Redo" },
      { id: "cut", label: "Cut" },
      { id: "copy", label: "Copy" },
      { id: "paste", label: "Paste" },
      { id: "find", label: "Find" },
    ],
  },
  {
    id: "selection",
    label: "Selection",
    items: [{ id: "select-all", label: "Select All" }],
  },
  {
    id: "view",
    label: "View",
    items: [
      { id: "view-chat", label: "Chat" },
      { id: "view-code", label: "Code" },
      { id: "explorer", label: "Toggle Explorer" },
      { id: "preview", label: "Open Preview" },
      { id: "terminal", label: "Toggle Terminal" },
      { id: "wrap", label: "Toggle Word Wrap" },
    ],
  },
  {
    id: "go",
    label: "Go",
    items: [
      { id: "goto-file", label: "Go to File" },
      { id: "goto-line", label: "Go to Line" },
    ],
  },
  {
    id: "run",
    label: "Run",
    items: [
      { id: "run", label: "Run File" },
      { id: "preview", label: "Open Preview" },
    ],
  },
  {
    id: "terminal",
    label: "Terminal",
    items: [
      { id: "new-term", label: "New Terminal" },
      { id: "terminal", label: "Toggle Terminal" },
      { id: "clear-term", label: "Clear Terminal" },
    ],
  },
];

export function AppMenu() {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <nav className="app-menu" aria-label="Application" onMouseLeave={() => setOpen(null)}>
      {MENUS.map((menu) => (
        <div key={menu.id} className="ide-menu">
          <button
            type="button"
            className={open === menu.id ? "on" : ""}
            onClick={() => setOpen((cur) => (cur === menu.id ? null : menu.id))}
            onMouseEnter={() => open && setOpen(menu.id)}
          >
            {menu.label}
          </button>
          {open === menu.id && (
            <ul>
              {menu.items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => {
                      setOpen(null);
                      emitMenu(item.id);
                    }}
                  >
                    {item.label}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </nav>
  );
}
