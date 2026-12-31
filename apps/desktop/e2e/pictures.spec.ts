import { expect, test } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// A finished picture in the chat, and the Settings page that sets pictures up. Nothing is fetched or painted.
test.describe.configure({ mode: "serial" });

const local = fs.mkdtempSync(path.join(os.tmpdir(), "void-e2e-local-"));
const workspace = path.join(local, "workspace");
// Empty app data, so that a model another program has on this PC is not part of the test.
const api = new TestApi(8775, "fixture", { env: { APPDATA: local, LOCALAPPDATA: local, VOID_WORKSPACE_ROOT: workspace } });
let main: Desktop;

test.beforeAll(async () => {
  await api.start();
  main = await launchDesktop(api);
  await setContentPixels(main.app, 1500, 950);
  // Drawn by the page itself: a hill and a sky.
  const png = await main.page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 960;
    canvas.height = 640;
    const c = canvas.getContext("2d");
    if (!c) return "";
    const sky = c.createLinearGradient(0, 0, 0, 640);
    sky.addColorStop(0, "#0b2036");
    sky.addColorStop(1, "#f0b070");
    c.fillStyle = sky;
    c.fillRect(0, 0, 960, 640);
    c.fillStyle = "#1c5a34";
    c.beginPath();
    c.ellipse(480, 700, 760, 300, 0, 0, Math.PI * 2);
    c.fill();
    return canvas.toDataURL("image/png").split(",")[1] ?? "";
  });
  fs.mkdirSync(path.join(workspace, "images"), { recursive: true });
  fs.writeFileSync(path.join(workspace, "images", "Green hill.png"), Buffer.from(png, "base64"));
});

test.afterAll(async () => {
  await main?.app.close();
  await api.stop();
});

test("a picture is shown in the reply and opens large beside the chat", async () => {
  const { page } = main;
  await page.getByLabel(/^Message/).first().fill("show a picture");
  await page.keyboard.press("Enter");
  const reply = page.locator(".message.assistant").last();
  await expect(reply.locator(".trail-head")).toContainText("Painting, step");
  const picture = reply.getByRole("img", { name: "A green hill under a wide sky" });
  await expect(picture).toBeVisible();
  await expect(reply.locator(".trail-head")).toContainText("Painted a picture");
  // Whole and undistorted, and not a second time as a file below.
  const shown = await picture.evaluate((i: HTMLImageElement) => i.clientWidth / i.clientHeight);
  expect(shown).toBeCloseTo(1.5, 1);
  await expect(reply.getByRole("button", { name: "Show Green hill.png", exact: true })).toHaveCount(1);
  await expect(reply.getByRole("button", { name: "Make it wider" })).toBeVisible();
  await shot(page, "picture-chat");

  await reply.getByRole("button", { name: "Show Green hill.png large" }).click();
  const pane = page.getByRole("complementary", { name: "Artifact" });
  await expect(pane.frameLocator("iframe").getByRole("img")).toBeVisible();
  await shot(page, "picture-pane");
  await pane.getByRole("button", { name: "Close the artifact" }).click();
});

test("Settings says what pictures need before anything is fetched", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const section = page.getByRole("region", { name: "Pictures" });
  await expect(section.getByRole("button", { name: /^Fetch what is missing \(18\.\d GB\)$/ })).toBeVisible();
  await expect(section.getByRole("link", { name: "Krea 2 Community License" })).toBeVisible();
  await expect(section).toContainText("stable-diffusion.cpp");
  await expect(section.getByRole("combobox")).toBeVisible();
  await section.scrollIntoViewIfNeeded();
  await shot(page, "settings-pictures");
});
