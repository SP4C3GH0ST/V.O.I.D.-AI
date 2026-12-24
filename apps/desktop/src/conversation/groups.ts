import type { Conversation } from "@void/contracts";

export interface Group {
  label: string;
  items: Conversation[];
}

/** Pinned chats, then the rest by when they were last used, in local time. Keeps the given order inside groups. */
export function groupConversations(items: readonly Conversation[], now: Date): Group[] {
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const daysAgo = (n: number) => new Date(midnight.getFullYear(), midnight.getMonth(), midnight.getDate() - n).getTime();
  const label = (c: Conversation): string => {
    if (c.pinned) return "Pinned";
    const t = Date.parse(c.updated_at);
    if (t >= midnight.getTime()) return "Today";
    if (t >= daysAgo(1)) return "Yesterday";
    if (t >= daysAgo(7)) return "Previous 7 days";
    return "Older";
  };
  return ["Pinned", "Today", "Yesterday", "Previous 7 days", "Older"]
    .map((name) => ({ label: name, items: items.filter((c) => label(c) === name) }))
    .filter((g) => g.items.length > 0);
}

/** The order the API returns: pinned first, then most recently used. */
export function sortConversations(items: readonly Conversation[]): Conversation[] {
  return [...items].sort(
    (a, b) => Number(b.pinned ?? false) - Number(a.pinned ?? false) || Date.parse(b.updated_at) - Date.parse(a.updated_at),
  );
}

export function titleOf(c: Conversation): string {
  return c.title ?? "New chat";
}
