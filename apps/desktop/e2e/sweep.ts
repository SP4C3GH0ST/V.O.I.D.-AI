import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const DAY_MS = 24 * 60 * 60 * 1000;

/** What earlier runs left behind: a few hundred of them take gigabytes. The last day stays, to look into a failure. */
export default function sweep(): void {
  for (const name of fs.readdirSync(os.tmpdir())) {
    if (!/^void-e2e-(api|profile|local)-/.test(name)) continue;
    const folder = path.join(os.tmpdir(), name);
    try {
      if (Date.now() - fs.statSync(folder).mtimeMs > DAY_MS) fs.rmSync(folder, { recursive: true, force: true });
    } catch {
      // Still in use, or gone already.
    }
  }
}
