/** Orders from the menus to the chat, which is always there but not always in front. */
export type MenuCommand =
  | "view-chat"
  | "chat-home"
  | "search-chats"
  | "attach-file"
  | "ask-code"
  | `code:${string}`;

export function emitMenu(command: MenuCommand): void {
  window.dispatchEvent(new CustomEvent("void-menu", { detail: command }));
}
