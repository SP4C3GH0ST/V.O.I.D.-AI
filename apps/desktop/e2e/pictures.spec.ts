import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { launchDesktop, ROOT, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// A finished picture and a video in the chat, and the Settings pages for models. Nothing is fetched or made.
test.describe.configure({ mode: "serial" });

const local = fs.mkdtempSync(path.join(os.tmpdir(), "void-e2e-local-"));
const workspace = path.join(local, "workspace");
// Empty app data, so that a model another program has on this PC is not part of the test.
const api = new TestApi(8775, "fixture", { env: { APPDATA: local, LOCALAPPDATA: local, VOID_WORKSPACE_ROOT: workspace, VOID_MODEL_DRIVES: "", OLLAMA_MODELS: "" } });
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
  // The clip of the stand-in engine, finished by the same code as a real one.
  const film = path.join(workspace, "videos", "Slow waves.mp4");
  fs.mkdirSync(path.dirname(film), { recursive: true });
  const make = [
    "import sys; from pathlib import Path; from tests.fake_painter import film; from void.pictures.reel import finish",
    "finish(film({'width': 320, 'height': 192, 'video_frames': 48, 'fps': 24}), Path(sys.argv[1]), 'Slow waves', 'Test')",
  ].join("; ");
  execFileSync(path.join(ROOT, ".venv", "Scripts", "python.exe"), ["-c", make, film], { cwd: ROOT });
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

test("a video plays in the reply, in its own player", async () => {
  const { page } = main;
  await page.getByRole("textbox", { name: /^Message/ }).fill("show a video");
  await page.keyboard.press("Enter");
  const reply = page.locator(".message.assistant").last();
  await expect(reply.locator(".trail-head")).toContainText("Filming, step");
  await expect(reply.locator(".trail-head")).toContainText("Filmed a video");
  const film = reply.locator("video");
  await expect(film).toBeVisible();
  await expect(film).toHaveAttribute("aria-label", "Waves roll onto a dark beach");
  // Read whole, with its length, and silent until the owner presses play.
  await expect.poll(() => film.evaluate((v: HTMLVideoElement) => (v.readyState >= 2 ? Math.round(v.duration) : 0))).toBe(2);
  expect(await film.evaluate((v: HTMLVideoElement) => v.paused)).toBe(true);
  await film.evaluate(async (v: HTMLVideoElement) => {
    v.muted = true;
    await v.play();
  });
  await expect.poll(() => film.evaluate((v: HTMLVideoElement) => v.currentTime > 0.2)).toBe(true);
  await film.evaluate((v: HTMLVideoElement) => v.pause());
  await shot(page, "video-chat");

  await reply.getByRole("button", { name: "Show Slow waves.mp4", exact: true }).click();
  const pane = page.getByRole("complementary", { name: "Artifact" });
  await expect(pane.frameLocator("iframe").locator("video")).toBeVisible();
  await pane.getByRole("button", { name: "Close the artifact" }).click();
});

test("Settings says what each picture and video model is and needs before anything is fetched", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const section = page.getByRole("region", { name: "Pictures and videos" });
  const krea = section.getByRole("listitem", { name: "Krea 2 Turbo" });
  await expect(krea.getByRole("button", { name: "Get Krea 2 Turbo" })).toHaveText(/^Get it \(18\.\d GB\)$/);
  await expect(krea.getByRole("link", { name: "Krea 2 Community License" })).toBeVisible();
  await expect(krea.getByRole("combobox", { name: "Folder for Krea 2 Turbo" })).toBeVisible();
  await expect(section.getByRole("listitem", { name: "Z-Image Turbo" })).toContainText("Free for every use");
  await expect(section.getByRole("listitem", { name: "MiniMax H3" })).toContainText("Not for use in the European Union");
  await expect(section).toContainText("stable-diffusion.cpp");
  await krea.scrollIntoViewIfNeeded();
  await shot(page, "settings-pictures");
});

test("Settings shows who does what, and which other models suit this PC", async () => {
  const { page } = main;
  const section = page.getByRole("region", { name: "AI models" });
  await expect(section.getByRole("combobox", { name: "Talking" })).toBeVisible();
  await expect(section.getByRole("combobox", { name: "Pages and code" })).toBeVisible();
  const gemma = section.getByRole("listitem", { name: "Gemma 4 12B" });
  await expect(gemma.getByRole("link", { name: "Apache 2.0" })).toBeVisible();
  // A name that is none is told at once, and nothing is fetched.
  await section.getByLabel("Any other open model").fill("not a model name");
  await section.locator("form").getByRole("button", { name: "Get it" }).click();
  await expect(section.getByRole("alert")).toContainText("That is not a model name");
  await section.scrollIntoViewIfNeeded();
  await shot(page, "settings-models");
});
