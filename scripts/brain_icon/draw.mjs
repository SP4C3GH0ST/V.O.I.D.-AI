// node draw.mjs <jobs.json>: [{ "out": "file.png", "look": { … } }]. Draws brain.ts in the Edge that comes with Windows.
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const desktop = path.join(here, "..", "..", "apps", "desktop");
const load = createRequire(path.join(desktop, "package.json"));
const vite = load("vite");
const { chromium } = load("@playwright/test");

const built = await vite.build({
  root: desktop,
  configFile: false,
  logLevel: "error",
  publicDir: false,
  resolve: { alias: { three: path.join(path.dirname(load.resolve("three")), "..") } },
  build: {
    write: false,
    minify: false,
    lib: { entry: path.join(here, "brain.ts"), formats: ["iife"], name: "Brain" },
  },
});
const code = (Array.isArray(built) ? built[0] : built).output[0].code;
const browser = await chromium.launch({
  channel: "msedge",
  headless: true,
  args: ["--use-angle=d3d11", "--ignore-gpu-blocklist"],
});
try {
  const page = await browser.newPage();
  page.on("pageerror", (e) => console.error(e.message));
  page.on("console", (m) => m.type() === "error" && console.error(m.text()));
  await page.setContent("<body></body>");
  await page.addScriptTag({ content: code });
  for (const { out, look } of JSON.parse(fs.readFileSync(process.argv[2], "utf8"))) {
    const picture = await page.evaluate((l) => window.draw(l), look);
    fs.writeFileSync(out, Buffer.from(picture.slice(picture.indexOf(",") + 1), "base64"));
  }
} finally {
  await browser.close();
}
