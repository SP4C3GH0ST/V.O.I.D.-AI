import { createStore } from "./store";

/** Which drop-down of the top bar is open, so that the status bar can open it too. */
export const panel = createStore<"bell" | "inbox" | null>(null);
