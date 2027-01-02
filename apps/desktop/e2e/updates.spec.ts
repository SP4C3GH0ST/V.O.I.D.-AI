import { expect, test } from "@playwright/test";
import { createHash, createPrivateKey, sign } from "node:crypto";
import http from "node:http";
import type { AddressInfo } from "node:net";
import { launchDesktop, shot, TestApi, type Desktop } from "./harness";

// A new version is offered in the window: later, when V.O.I.D. closes, or now. GitHub is a small server in this test, and
// the setup program is a file of zeros. Nothing is installed: scripts/try-package.ps1 tries that part.
test.describe.configure({ mode: "serial" });

const PROGRAM = Buffer.alloc(3_000_000);
const SHA256 = createHash("sha256").update(PROGRAM).digest("hex");
// The key of this test, 00 01 02 ... 1f, in the wrapping that Node wants. tests/updates_api.py knows its public half.
const KEY = createPrivateKey({
  key: Buffer.concat([Buffer.from("302e020100300506032b657004220420", "hex"), Buffer.from(Array.from({ length: 32 }, (_, i) => i))]),
  format: "der",
  type: "pkcs8",
});
const COMMIT = "c0".repeat(20);
let version = "0.99.1";
let announced = true;
const page_ = http.createServer((ask, answer) => {
  const at = `http://127.0.0.1:${(page_.address() as AddressInfo).port}`;
  const name = `VOID-Setup-${version}.exe`;
  if (ask.url === "/latest") {
    if (!announced) return answer.writeHead(404).end();
    answer.writeHead(200, { "Content-Type": "application/json" });
    return answer.end(
      JSON.stringify({
        tag_name: `v${version}`,
        name: `V.O.I.D. ${version}`,
        body: "- Pictures are made faster\n- A new voice",
        html_url: `https://github.com/SP4C3GH0ST/V.O.I.D.-AI/releases/tag/v${version}`,
        assets: [
          { name, size: PROGRAM.length, digest: `sha256:${SHA256}`, browser_download_url: `${at}/${name}` },
          { name: `${name}.sig`, size: 300, browser_download_url: `${at}/${name}.sig` },
        ],
      }),
    );
  }
  if (ask.url?.endsWith(".sig")) {
    const text = `V.O.I.D. release\nversion ${version}\nsha256 ${SHA256}\ncommit ${COMMIT}\n`;
    return answer.end(JSON.stringify({ commit: COMMIT, signature: sign(null, Buffer.from(text), KEY).toString("hex") }));
  }
  // In pieces, so that there is time to see how far it is.
  answer.writeHead(200, { "Content-Length": PROGRAM.length });
  let sent = 0;
  const timer = setInterval(() => {
    answer.write(PROGRAM.subarray(sent, (sent += 300_000)));
    if (sent >= PROGRAM.length) {
      clearInterval(timer);
      answer.end();
    }
  }, 250);
  return undefined;
});

let api: TestApi;
let main: Desktop;

test.beforeAll(async () => {
  await new Promise<void>((listening) => page_.listen(0, "127.0.0.1", listening));
  const url = `http://127.0.0.1:${(page_.address() as AddressInfo).port}/latest`;
  api = new TestApi(8793, "fixture", { module: "tests.updates_api", env: { VOID_UPDATE_PAGE: url } });
  await api.start();
  main = await launchDesktop(api);
});

test.afterAll(async () => {
  await main?.app.close().catch(() => undefined);
  await api?.stop();
  page_.close();
});

test("looking for updates says when there is none", async () => {
  const { page } = main;
  announced = false;
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const part = page.getByRole("region", { name: "Updates" });
  await expect(part).toContainText("not looked yet");
  await part.getByRole("button", { name: "Look for updates" }).click();
  await expect(part).toContainText("you have it");
  await expect(part).toContainText("looked today at");
  await expect(page.getByRole("button", { name: "Update now" })).toHaveCount(0);
});

test("a new version is offered, can wait, and can be left for when V.O.I.D. closes", async () => {
  const { page } = main;
  announced = true;
  await page.getByRole("menuitem", { name: "File" }).click();
  await page.getByRole("menuitem", { name: "Look for updates" }).click();
  const line = page.locator(".banner.update");
  await expect(line).toContainText("Version 0.99.1 of V.O.I.D. is here.");
  await line.getByRole("button", { name: "What is new" }).click();
  await expect(line).toContainText("Pictures are made faster");
  await page.getByRole("region", { name: "Updates" }).evaluate((part) => part.scrollIntoView({ block: "start" }));
  await shot(page, "update-offered");
  await line.getByRole("button", { name: "Later" }).click();
  await expect(line).toHaveCount(0);

  const part = page.getByRole("region", { name: "Updates" });
  await expect(part).toContainText("0.99.1");
  await part.getByRole("button", { name: "When I close V.O.I.D." }).click();
  await expect(line).toContainText("is installed when you close V.O.I.D.");
  await expect.poll(() => api.kept("update/plan.json"), { timeout: 15_000 }).toContain('"reopen": false');
  await shot(page, "update-when-closed");
  await line.getByRole("button", { name: "OK" }).click();
  await expect(line).toHaveCount(0);
  await expect(part).toContainText("is installed when you close V.O.I.D.");
  await part.getByRole("button", { name: "Not now" }).click();
  await expect.poll(() => api.kept("update/plan.json")).toBe("");

  const daily = part.getByLabel("Look for new versions once a day");
  await daily.uncheck();
  await expect.poll(() => api.kept("update/state.json")).toContain('"look": false');
  await daily.check();
});

test("Update now fetches it, says how far it is, and closes the window by itself", async () => {
  const { app, page } = main;
  const ended = new Promise<boolean>((resolve) => {
    app.process().once("exit", () => resolve(true));
    setTimeout(() => resolve(false), 30_000);
  });
  await page.getByRole("region", { name: "Updates" }).getByRole("button", { name: "Update now" }).click();
  await expect(page.locator(".banner.update")).toContainText(/Fetching version 0\.99\.1, \d+ percent/);
  await shot(page, "update-fetching");
  expect(await ended).toBe(true);
  const plan = JSON.parse(api.kept("update/plan.json")) as Record<string, unknown>;
  expect([plan.version, plan.reopen, plan.file]).toEqual(["0.99.1", true, "VOID-Setup-0.99.1.exe"]);
});
