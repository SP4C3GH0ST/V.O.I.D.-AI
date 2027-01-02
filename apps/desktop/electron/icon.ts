import { nativeImage, type BrowserWindow, type Tray } from "electron";
import path from "node:path";

/**
 * OS chrome uses the 3D brain of scripts/make_brain_icon.py (void.ico / tray.png) so taskbar matches the shortcut.
 * The in-app topbar brand uses yellow icon.png from the renderer — do not overwrite with that here.
 */
export function applyStaticIcon(assets: string, window: BrowserWindow, tray: Tray): () => void {
  const taskbar = nativeImage.createFromPath(path.join(assets, process.platform === "win32" ? "void.ico" : "tray.png"));
  const small = nativeImage.createFromPath(path.join(assets, "tray.png"));
  if (!window.isDestroyed() && !taskbar.isEmpty()) window.setIcon(taskbar);
  if (!tray.isDestroyed() && !small.isEmpty()) tray.setImage(small);
  return () => undefined;
}
