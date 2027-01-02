import type { CodeFolder, EditKey, ShellChoice } from "../../electron/bridge";
import { canPreview, isPage, runCommand, viewOnly } from "../code/languages";
import { activeTab, beside, code, workbench } from "../code/state";
import { terminals } from "../code/terminals";
import * as bench from "../code/workbench";
import { emitMenu } from "../menuBus";
import { PALETTE_LABELS, PALETTES, type Appearance } from "../settings";
import { lookForUpdates } from "../updates";
import type { Entry, Menu } from "./items";

/** What the menus need from the window around them. */
export interface Shell {
  screens: readonly { id: string; label: string }[];
  screen: string;
  go: (id: string) => void;
  appearance: Appearance;
  setAppearance: (patch: Partial<Appearance>) => void;
  orb: boolean;
  setOrb: (on: boolean) => void;
  stopAll: () => void;
  recent: readonly CodeFolder[];
  shells: readonly ShellChoice[];
}

/** The menus as they are now: what cannot be done at the moment is grey, what is on has a mark. */
export function menusOf(shell: Shell): Menu[] {
  const s = code.get();
  const inCode = shell.screen === "home" && workbench.get() === "code";
  const tab = inCode ? activeTab(s) : null;
  const file = tab?.kind === "file" && !s.shut[tab.path] ? tab.path : null;
  const locked = s.folder?.readOnly ?? false;
  const terms = terminals.state.get();

  const toCode = (run: () => void) => () => {
    shell.go("home");
    workbench.set("code");
    run();
  };
  /** In the editor its own command, everywhere else the same as the key. */
  const edit = (key: EditKey, own: string | null) => () => {
    if (own && bench.editing()) bench.tell(own);
    else void window.void.press(key);
  };
  const editor = (label: string, keys: string | undefined, action: string): Entry => ({ label, ...(keys ? { keys, shown: true } : {}), off: !file, run: () => bench.tell(action) });
  const toggleTerminal = toCode(() => bench.set({ terminalOpen: !(inCode && s.terminalOpen) }));

  return [
    {
      label: "File",
      items: [
        { label: "New chat", ...(inCode ? {} : { keys: "Ctrl+N", shown: true }), run: () => emitMenu("chat-home") },
        { label: "New file…", ...(inCode ? { keys: "Ctrl+N" } : {}), off: !s.folder || locked, run: toCode(() => bench.set({ sideOpen: true, side: "files", asking: "new" })) },
        { label: "New project…", run: toCode(() => bench.set({ asking: "project" })) },
        null,
        { label: "Open file…", keys: "Ctrl+O", run: toCode(() => void bench.pickFile()) },
        { label: "Open folder…", keys: "Ctrl+Shift+O", run: toCode(() => void bench.openFolder()) },
        {
          label: "Open recent",
          off: shell.recent.length === 0,
          items: shell.recent.map((f) => ({ label: f.name, checked: f.id === s.folder?.id, run: toCode(() => void bench.openFolder(f.id)) })),
        },
        { label: "Add file to chat…", run: () => emitMenu("attach-file") },
        null,
        { label: "Save", keys: "Ctrl+S", off: !file || locked, run: () => void bench.save() },
        { label: "Save all", keys: "Ctrl+Alt+S", off: s.dirty.length === 0, run: () => void bench.saveAll() },
        null,
        { label: "Close tab", keys: "Ctrl+W", off: !tab, run: () => tab && void bench.closeTab(tab.id) },
        { label: "Close all tabs", off: !inCode || s.tabs.length === 0, run: () => void bench.closeAll() },
        { label: "Close folder", off: !s.folder, run: () => void bench.closeFolder() },
        null,
        { label: "Settings", keys: "Ctrl+,", run: () => shell.go("settings") },
        { label: "Look for updates", run: () => (shell.go("settings"), void lookForUpdates()) },
        { label: "Exit", run: () => void window.void.quit() },
      ],
    },
    {
      label: "Edit",
      items: [
        { label: "Undo", keys: "Ctrl+Z", shown: true, run: edit("undo", "undo") },
        { label: "Redo", keys: "Ctrl+Y", shown: true, run: edit("redo", "redo") },
        null,
        { label: "Cut", keys: "Ctrl+X", shown: true, run: edit("cut", null) },
        { label: "Copy", keys: "Ctrl+C", shown: true, run: edit("copy", null) },
        { label: "Paste", keys: "Ctrl+V", shown: true, run: edit("paste", null) },
        null,
        editor("Find", "Ctrl+F", "actions.find"),
        editor("Replace", "Ctrl+H", "editor.action.startFindReplaceAction"),
        { label: "Find in all files", keys: "Ctrl+Shift+F", off: !s.folder, run: toCode(() => bench.set({ sideOpen: true, side: "search" })) },
        { label: "Search chats", ...(inCode ? {} : { keys: "Ctrl+K", shown: true }), run: () => emitMenu("search-chats") },
        null,
        editor("Comment lines", "Ctrl+/", "editor.action.commentLine"),
        editor("Rename everywhere", "F2", "editor.action.rename"),
        editor("Format file", "Shift+Alt+F", "editor.action.formatDocument"),
        { label: "Change with V.O.I.D.…", ...(inCode ? { keys: "Ctrl+K" } : {}), off: !file || locked, run: () => bench.set({ asking: "change" }) },
      ],
    },
    {
      label: "Selection",
      items: [
        { label: "Select all", keys: "Ctrl+A", shown: true, run: edit("selectAll", "editor.action.selectAll") },
        editor("Select more", "Shift+Alt+Right", "editor.action.smartSelect.expand"),
        editor("Select less", "Shift+Alt+Left", "editor.action.smartSelect.shrink"),
        null,
        editor("Move line up", "Alt+Up", "editor.action.moveLinesUpAction"),
        editor("Move line down", "Alt+Down", "editor.action.moveLinesDownAction"),
        editor("Copy line up", "Shift+Alt+Up", "editor.action.copyLinesUpAction"),
        editor("Copy line down", "Shift+Alt+Down", "editor.action.copyLinesDownAction"),
        null,
        editor("Cursor above", "Ctrl+Alt+Up", "editor.action.insertCursorAbove"),
        editor("Cursor below", "Ctrl+Alt+Down", "editor.action.insertCursorBelow"),
        editor("Add the next same word", "Ctrl+D", "editor.action.addSelectionToNextFindMatch"),
        editor("Select all same words", "Ctrl+Shift+L", "editor.action.selectHighlights"),
      ],
    },
    {
      label: "View",
      items: [
        { label: "All commands…", keys: "Ctrl+Shift+P", run: () => bench.set({ asking: "command" }) },
        null,
        { label: "Chat", checked: shell.screen === "home" && !inCode, keys: "Ctrl+Alt+1", run: () => emitMenu("view-chat") },
        { label: "Code", checked: inCode, keys: "Ctrl+Alt+2", run: toCode(() => undefined) },
        null,
        {
          label: "Theme",
          items: PALETTES.map((p) => ({ label: PALETTE_LABELS[p], checked: shell.appearance.palette === p, run: () => shell.setAppearance({ palette: p }) })),
        },
        {
          label: "Persona",
          items: [
            { label: "Brain", checked: shell.appearance.enable3d && shell.appearance.display === "brain", run: () => shell.setAppearance({ enable3d: true, display: "brain" }) },
            { label: "Face", checked: shell.appearance.enable3d && shell.appearance.display === "face", run: () => shell.setAppearance({ enable3d: true, display: "face" }) },
            { label: "Off", checked: !shell.appearance.enable3d, run: () => shell.setAppearance({ enable3d: false }) },
            null,
            { label: "Orb on the desktop", checked: shell.orb, run: () => shell.setOrb(!shell.orb) },
          ],
        },
        {
          label: "Motion",
          items: [
            { label: "As Windows is set", checked: shell.appearance.motion === "system", run: () => shell.setAppearance({ motion: "system" }) },
            { label: "Full", checked: shell.appearance.motion === "full", run: () => shell.setAppearance({ motion: "full" }) },
            { label: "Reduced", checked: shell.appearance.motion === "reduced", run: () => shell.setAppearance({ motion: "reduced" }) },
          ],
        },
        null,
        { label: "Side menu", checked: inCode && s.sideOpen, off: !s.folder, keys: "Ctrl+B", run: toCode(() => bench.set({ sideOpen: !(inCode && s.sideOpen) })) },
        { label: "Terminal", checked: inCode && s.terminalOpen, keys: "Ctrl+`", run: toggleTerminal },
        { label: "Chat beside the code", checked: inCode && beside.get() === "chat", keys: "Ctrl+Alt+B", run: toCode(() => beside.set(inCode && beside.get() !== "none" ? "none" : "chat")) },
        { label: "Persona beside the code", checked: inCode && beside.get() === "persona", run: toCode(() => beside.set("persona")) },
        null,
        { label: "Wrap long lines", checked: s.wrap, keys: "Alt+Z", run: () => bench.set({ wrap: !s.wrap }) },
        { label: "Overview of the file", checked: s.minimap, run: () => bench.set({ minimap: !s.minimap }) },
        null,
        { label: "Larger", keys: "Ctrl+=", run: () => void window.void.zoom(1) },
        { label: "Smaller", keys: "Ctrl+-", run: () => void window.void.zoom(-1) },
        { label: "Normal size", keys: "Ctrl+0", run: () => void window.void.zoom(0) },
        { label: "Full screen", keys: "F11", run: () => void window.void.toggleFullScreen() },
      ],
    },
    {
      label: "Go",
      items: [
        ...shell.screens.map((screen) => ({ label: screen.label, checked: shell.screen === screen.id, run: () => shell.go(screen.id) })),
        null,
        { label: "File…", keys: "Ctrl+P", off: !s.folder, run: toCode(() => bench.set({ asking: "file" })) },
        { label: "Line…", ...(inCode ? { keys: "Ctrl+G" } : {}), off: !file, run: () => bench.set({ asking: "line" }) },
        editor("Definition", "F12", "editor.action.revealDefinition"),
        editor("All uses", "Shift+F12", "editor.action.goToReferences"),
        editor("Next problem", "F8", "editor.action.marker.next"),
        null,
        { label: "Next tab", keys: "Ctrl+Tab", off: !inCode || s.tabs.length < 2, run: () => bench.step(1) },
        { label: "Previous tab", keys: "Ctrl+Shift+Tab", off: !inCode || s.tabs.length < 2, run: () => bench.step(-1) },
      ],
    },
    {
      label: "Run",
      items: [
        { label: file && !runCommand(file) && canPreview(file) ? "Show the page" : "Run file", keys: "F5", off: !file || (!runCommand(file) && !canPreview(file)), run: () => void bench.run() },
        { label: "Preview", keys: "Ctrl+Shift+V", off: !file || !canPreview(file), run: () => file && void bench.openFile(file, { kind: "view" }) },
        { label: "Open in browser", off: !tab || !isPage(tab.path), run: () => tab && void bench.openOutside(tab.path) },
        { label: "Open in its own app", off: !tab || !(viewOnly(tab.path) || canPreview(tab.path)) || isPage(tab.path), run: () => tab && void bench.openOutside(tab.path) },
        null,
        { label: "Stop everything", keys: "Ctrl+Shift+S", shown: true, run: shell.stopAll },
      ],
    },
    {
      label: "Terminal",
      items: [
        { label: "New terminal", keys: "Ctrl+Shift+`", run: toCode(() => void bench.terminalIn("")) },
        {
          label: "New terminal with",
          off: shell.shells.length === 0,
          items: shell.shells.map((sh) => ({
            label: sh.label,
            run: toCode(() => {
              bench.set({ terminalOpen: true });
              void terminals.start(code.get().folder?.id ?? null, sh.id);
            }),
          })),
        },
        null,
        { label: inCode && s.terminalOpen ? "Hide the terminal" : "Show the terminal", run: toggleTerminal },
        { label: "Clear", off: !terms.active, run: terminals.clear },
        { label: "Close this terminal", off: !terms.active, run: () => void terminals.kill() },
        null,
        { label: "Run the open file here", off: !file || !runCommand(file), run: () => void bench.run() },
      ],
    },
  ];
}
