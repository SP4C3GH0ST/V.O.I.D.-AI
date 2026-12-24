import { nativeImage, systemPreferences, type BrowserWindow, type NativeImage, type Tray } from "electron";
import path from "node:path";

const FRAME_MS = 110;

/** Plays the brain icon in the taskbar and tray. Still when Windows animation effects are turned off. */
export function animateIcon(assets: string, window: BrowserWindow, tray: Tray): () => void {
  const strip = nativeImage.createFromPath(path.join(assets, "icon-frames.png"));
  const { width, height } = strip.getSize();
  if (!height || systemPreferences.getAnimationSettings().prefersReducedMotion) return () => undefined;
  const frames: { large: NativeImage; small: NativeImage }[] = [];
  for (let x = 0; x + height <= width; x += height) {
    const large = strip.crop({ x, y: 0, width: height, height });
    frames.push({ large, small: large.resize({ width: 32, height: 32, quality: "best" }) });
  }
  let i = 0;
  const timer = setInterval(() => {
    const frame = frames[i++ % frames.length];
    if (!frame) return;
    if (!window.isDestroyed()) window.setIcon(frame.large);
    if (!tray.isDestroyed()) tray.setImage(frame.small);
  }, FRAME_MS);
  return () => clearInterval(timer);
}
