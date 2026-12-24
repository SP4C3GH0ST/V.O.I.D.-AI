import type { FrameStats } from "./visual";

export interface FrameSnapshot extends FrameStats {
  at: number;
  status: string;
  gpu: string;
}

let latest: FrameSnapshot | null = null;
let gpu = "unknown";
const listeners = new Set<(s: FrameSnapshot) => void>();

export function setGpu(name: string): void {
  gpu = name;
}

/** Records a measured frame window, shows it in Settings and writes it to the desktop log via the main process. */
export function recordFrames(view: "main" | "orb", status: string, stats: FrameStats): void {
  latest = { ...stats, at: Date.now(), status, gpu };
  for (const fn of listeners) fn(latest);
  void window.void.reportFrames({ view, status, gpu, ...stats });
}

export function latestFrames(): FrameSnapshot | null {
  return latest;
}

export function onFrames(fn: (s: FrameSnapshot) => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}
