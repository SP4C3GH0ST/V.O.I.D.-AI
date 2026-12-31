import type { ReadyOut } from "@void/contracts";

const WORK: Record<string, string> = { code: "pages and code", documents: "documents", deep: "research" };

/** "about 40 seconds", "about 3 minutes". Coarse, because a drive is not steady. */
export function about(seconds: number): string {
  if (seconds < 8) return "a few seconds";
  if (seconds < 55) return `about ${Math.round(seconds / 10) * 10} seconds`;
  const minutes = Math.max(1, Math.round(seconds / 60));
  return `about ${minutes} minute${minutes === 1 ? "" : "s"}`;
}

/** What the owner is told about models that are loading or have just come. Null when there is nothing to say. */
export function modelNews(ready: ReadyOut | null): string | null {
  if (!ready) return null;
  const { coming, stand_in: standIn, warming = [] } = ready;
  const work = coming ? WORK[coming.work] : undefined;
  if (coming && !coming.ready) {
    const when = about(coming.seconds);
    if (standIn && coming.picked) return `${standIn} answers until ${coming.name} is here, in ${when}.`;
    if (standIn && coming.work === "chat") return `${standIn} gives quick answers for now. ${coming.name} answers better and takes over in ${when}.`;
    if (work) return `${coming.name} is better at ${work}. It is on its way and ready in ${when}.`;
    return `Loading ${coming.name}, ready in ${when}\u2026 other services stay available.`;
  }
  if (warming.length > 0) return `Loading ${warming.join(", ")}\u2026 other services stay available.`;
  if (coming?.ready && coming.picked) return `${coming.name} is here and answers from now on.`;
  if (coming?.ready && coming.work === "chat") return `${coming.name} is here. Better answers from now on.`;
  if (coming?.ready && work) return `${coming.name} is ready for ${work}. Ask again to have it made with it.`;
  return null;
}
