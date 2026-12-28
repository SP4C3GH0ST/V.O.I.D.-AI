export type MenuCommand = string;

export function emitMenu(command: MenuCommand): void {
  window.dispatchEvent(new CustomEvent("void-menu", { detail: command }));
}

export function emitIde(command: MenuCommand): void {
  window.dispatchEvent(new CustomEvent("void-ide-command", { detail: command }));
}
