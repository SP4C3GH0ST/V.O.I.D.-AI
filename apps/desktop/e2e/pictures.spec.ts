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
const api = new TestApi(8775, "fixture", { env: { APPDATA: local, LOCALAPPDATA: local, VOID_WORKSPACE_ROOT: workspace, VOID_MODEL_DRIVES: "", OLLAMA_MODELS: "", VOID_MODEL_LIBRARY: path.join(local, "library") } });
let main: Desktop;

test.beforeAll(async () => {
  execFileSync(path.join(ROOT, ".venv", "Scripts", "python.exe"), [path.join(ROOT, "tests", "model_library.py"), path.join(local, "library")]);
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

test("a picture and a video each have a button beside the message box, with their own models and options", async () => {
  const { page } = main;
  await page.locator("body").press("Control+n");
  const starter = page.getByRole("button", { name: /^Make a picture/ });
  await expect(starter).toBeVisible();
  await shot(page, "make-start");
  await page.getByRole("button", { name: "Picture", exact: true }).click();
  const options = page.getByRole("group", { name: "Picture options" });
  await expect(options).toContainText("Z-Image Turbo");
  await expect(page.getByRole("group", { name: "Reply mode" })).toHaveCount(0);
  await options.getByText("Wide", { exact: true }).click();
  await options.getByText("Draft", { exact: true }).click();

  // One list for every model, with names a person can read.
  const pick = page.getByRole("button", { name: "Model", exact: true });
  await pick.click();
  const list = page.getByRole("listbox", { name: "Models" });
  await expect(list.getByRole("group", { name: "Pictures" }).getByRole("option")).toHaveCount(3);
  await expect(list.getByRole("option", { name: /^Gemma 4 12B/ })).toBeVisible();
  await expect(list).not.toContainText("ollama/");
  await expect(list).toBeInViewport({ ratio: 1 });
  await shot(page, "make-models");
  await list.getByRole("option", { name: /^Krea 2 Turbo/ }).click();
  await expect(options).toContainText("Krea 2 Turbo");
  await expect(pick).toHaveText("Krea 2 Turbo");
  const box = page.locator("#composer");
  await expect(box).toHaveAttribute("placeholder", "Describe the picture you want");
  await box.fill("a green hill under a wide sky");
  await shot(page, "make-picture");
  await box.press("Enter");
  const reply = page.locator(".message.assistant").last();
  await expect(reply.getByRole("img", { name: "A green hill under a wide sky" })).toBeVisible();
  await expect(reply.locator(".message-meta")).toContainText("Picture");
  const sent = await page.evaluate(async () => {
    const all = await window.void.recentEvents();
    return all.ok ? all.value.findLast((e) => e.type === "conversation.user_submitted")?.payload : null;
  });
  expect(sent).toMatchObject({ make: { kind: "picture", model: "krea2-turbo", shape: "wide", quick: true } });

  // The video button takes over where this PC may make videos. Going back to the chat leaves the picture settings alone.
  const video = page.getByRole("button", { name: "Video", exact: true });
  if (await video.count()) {
    await video.click();
    const film = page.getByRole("group", { name: "Video options" });
    await film.getByText("5 s", { exact: true }).click();
    await expect(film.getByRole("radio", { name: "5 s" })).toBeChecked();
    await shot(page, "make-video");
    await page.getByRole("button", { name: "Back to chat, without videos" }).click();
  } else await page.getByRole("button", { name: "Back to chat, without pictures" }).click();
  await expect(page.getByRole("group", { name: "Reply mode" })).toBeVisible();
  await expect(pick).toHaveText("Auto");
  await page.getByRole("button", { name: "Picture", exact: true }).click();
  await expect(options.getByRole("radio", { name: "Wide" })).toBeChecked();
  await page.getByRole("button", { name: "Picture", exact: true }).click();
  await expect(options).toHaveCount(0);
});

test("Settings says what each picture and video model is and needs before anything is fetched", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const section = page.getByRole("region", { name: "Models", exact: true });
  const krea = section.getByRole("listitem", { name: "Krea 2 Turbo" });
  await expect(krea.getByRole("button", { name: "Get Krea 2 Turbo" })).toHaveText(/^Get it \(18\.\d GB\)$/);
  await expect(krea.getByRole("link", { name: "Krea 2 Community License" })).toBeVisible();
  // Which of the two depends on how full the drives of this PC are.
  const folder = krea.getByRole("combobox", { name: "Folder for Krea 2 Turbo" });
  await expect(folder.or(krea.getByText("No drive on this PC has that much free."))).toBeVisible();
  expect(await krea.getByRole("button", { name: "Get Krea 2 Turbo" }).isEnabled()).toBe((await folder.count()) === 1);
  await expect(section.getByRole("listitem", { name: "Z-Image Turbo" })).toContainText("Free for every use");
  await expect(section.getByRole("listitem", { name: "MiniMax H3" })).toContainText("Not for use in the European Union");
  await expect(section).toContainText("stable-diffusion.cpp");
  await krea.scrollIntoViewIfNeeded();
  await shot(page, "settings-pictures");
});

test("Settings shows who does what, and which other models suit this PC", async () => {
  const { page } = main;
  const section = page.getByRole("region", { name: "Models", exact: true });
  await expect(section.getByRole("combobox", { name: "Talking" })).toBeVisible();
  await expect(section.getByRole("combobox", { name: "Pages and code" })).toBeVisible();
  const gemma = section.getByRole("listitem", { name: "Gemma 4 12B" }).first();
  await expect(gemma).toContainText("Apache 2.0");
  await section.scrollIntoViewIfNeeded();
  await shot(page, "settings-models");
  // What came out since then is looked up in the library, here an invented one, and told apart.
  const fresh = section.getByRole("list", { name: "New models" }).getByRole("listitem");
  await expect(fresh.first()).toBeVisible({ timeout: 60_000 });
  await expect(fresh.first()).toContainText("Aurora 3");
  await expect(fresh.first()).toContainText("licence: Apache 2.0");
  await expect(section.getByRole("heading", { name: "New, and not tried with V.O.I.D. yet" })).toBeVisible();
  await fresh.first().scrollIntoViewIfNeeded();
  await shot(page, "settings-new-models");
});

test("a model is added by its path or its name, and told what it is before anything happens", async () => {
  const { page } = main;
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "void-e2e-models-"));
  const file = path.join(folder, "Little-Poet-Q4_K_M.gguf");
  fs.writeFileSync(file, tinyModel());
  const adding = page.getByRole("form", { name: "Add a model" });
  const field = adding.getByLabel("Add a model", { exact: true });
  await field.fill(file);
  await adding.getByRole("button", { name: "Look at it" }).click();
  await expect(adding).toContainText("Language model: Little Poet");
  await expect(adding.getByRole("button", { name: "Add it" })).toBeEnabled();
  await adding.scrollIntoViewIfNeeded();
  await shot(page, "settings-add-model");
  // What is no model is told as such, and cannot be added.
  const other = path.join(folder, "notes.txt");
  fs.writeFileSync(other, "only words");
  await field.fill(other);
  await adding.getByRole("button", { name: "Look at it" }).click();
  await expect(adding.getByRole("button", { name: "Add it" })).toHaveCount(0);
  // A name that is none is told at once, and nothing is fetched.
  await field.fill("not a model name");
  await adding.getByRole("button", { name: "Get it from the internet" }).click();
  await expect(adding.getByRole("alert")).toContainText("That is not a model name");
  await field.fill("");
  fs.rmSync(folder, { recursive: true, force: true });
});

/** The head of a model file with a name and a build, and nothing else in it. */
function tinyModel(): Buffer {
  const text = (s: string) => {
    const length = Buffer.alloc(8);
    length.writeBigUInt64LE(BigInt(Buffer.byteLength(s)));
    return Buffer.concat([length, Buffer.from(s)]);
  };
  const word = Buffer.from([8, 0, 0, 0]);
  const facts = { "general.architecture": "llama", "general.type": "model", "general.name": "Little Poet" };
  const head = Buffer.alloc(20);
  head.writeUInt32LE(3, 0);
  head.writeBigUInt64LE(0n, 4);
  head.writeBigUInt64LE(BigInt(Object.keys(facts).length), 12);
  return Buffer.concat([Buffer.from("GGUF"), head, ...Object.entries(facts).flatMap(([k, v]) => [text(k), word, text(v)]), Buffer.alloc(64)]);
}
