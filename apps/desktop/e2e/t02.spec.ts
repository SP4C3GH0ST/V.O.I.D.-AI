import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { apiPost, launchDesktop, TestApi, LONG_MESSAGE, recordStatuses, setContentPixels, shot, statuses, type Desktop } from "./harness";

// T02: the core reflects real state, Stop works, disconnection is visible, reduced motion holds still,
// and every live screen passes automated accessibility checks.
test.describe.configure({ mode: "serial" });

const api = new TestApi();
let main: Desktop;

const core = (page: Page) => page.getByTestId("core-stage");

async function startLongRun(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Home" }).click();
  await page.locator("#composer").fill(LONG_MESSAGE);
  await page.locator("#composer").press("Enter");
  await expect(core(page)).toHaveAttribute("data-status", /planning|executing/);
}

async function axe(page: Page, label: string): Promise<void> {
  // Legacy mode runs in the page itself; the default opens a new tab, which Electron does not support.
  const result = await new AxeBuilder({ page }).setLegacyMode(true).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  const blocking = result.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  const summary = blocking.map((v) => `${v.id} (${v.impact}): ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
  expect(summary, `accessibility violations on ${label}`).toEqual([]);
}

test.beforeAll(async () => {
  await api.start();
  main = await launchDesktop(api);
  await setContentPixels(main.app, 1920, 1080);
});

test.afterAll(async () => {
  await main?.app.close();
  await api.stop();
});

test("connects and shows idle with the fixture label", async () => {
  const { page } = main;
  await expect(core(page)).toHaveAttribute("data-status", "idle");
  await expect(page.getByText("FIXTURE MODE")).toBeVisible();
  await page.waitForTimeout(1500);
  await shot(page, "1080p-home-idle");
});

test("a run moves the core to working, shows a satellite, then returns to idle", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "New conversation" }).click();
  await expect(page.getByRole("heading", { name: "What's on your mind?" })).toBeVisible();
  await recordStatuses(page);
  await startLongRun(page);
  await expect(core(page)).toHaveAttribute("data-status", "executing");
  await expect(page.getByRole("list", { name: "Active runs" }).getByRole("listitem")).toHaveCount(1);
  await expect(page.getByRole("list", { name: "Systems" })).toContainText(/updates\/s/);
  await page.waitForTimeout(1200);
  await shot(page, "1080p-home-executing");
  await expect(core(page)).toHaveAttribute("data-status", "idle", { timeout: 30_000 });
  const seen = await statuses(page);
  expect(seen).toContain("executing");
  expect(seen.at(-1)).toBe("idle");
  await expect(page.getByRole("list", { name: "Active runs" })).toHaveCount(0);
});

test("a message sent immediately after New conversation lands in the new conversation", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "New conversation" }).click();
  await page.locator("#composer").fill("race check");
  await page.locator("#composer").press("Enter");
  await expect(page.locator(".message.assistant .bubble").last()).toContainText("[FIXTURE] echo: race check");
  await expect(page.locator(".message.user")).toHaveCount(1);
  await expect(page.locator(".conversation").first()).toHaveAttribute("aria-current", "true");
  await expect(page.locator(".conversation").first()).toContainText("race check");
  await expect(core(page)).toHaveAttribute("data-status", "idle");
});

const scrollTop = (page: Page) => page.locator(".messages").evaluate((el) => el.scrollTop);
const gap = (page: Page) => page.locator(".messages").evaluate((el) => el.scrollHeight - el.clientHeight - el.scrollTop);

const FORMATTED = [
  "# Heading",
  "Some **bold** text and `inline`.",
  "```python",
  "def f(x):",
  "    return x + 1",
  "```",
  "| a | b |",
  "| - | - |",
  "| 1 | 2 |",
  "<img src=x onerror=alert(1)>",
  "![pic](https://example.com/x.png)",
].join("\n");

test("one chat can be read while another is replying", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "New conversation" }).click();
  await page.locator("#composer").fill(`reading ${LONG_MESSAGE}`);
  await page.locator("#composer").press("Enter");
  await expect(core(page)).toHaveAttribute("data-status", "executing");
  await expect(core(page)).toHaveAttribute("data-status", "idle", { timeout: 30_000 });
  await expect.poll(() => gap(page)).toBeLessThan(3);

  // Another chat starts a long reply; this one is scrolled up and must stay exactly there.
  const other = await apiPost<{ id: string }>(api, "/v1/conversations");
  await apiPost(api, `/v1/conversations/${other.id}/messages`, { text: `background ${LONG_MESSAGE}` });
  await expect(core(page)).toHaveAttribute("data-status", "executing");
  await page.locator(".messages").hover();
  await page.mouse.wheel(0, -200);
  await expect.poll(() => gap(page)).toBeGreaterThan(100);
  await page.waitForTimeout(400);
  const before = await scrollTop(page);
  await page.waitForTimeout(2000);
  await expect(core(page)).toHaveAttribute("data-status", "executing");
  expect(await scrollTop(page)).toBe(before);

  // The position survives a visit to another screen, and Latest returns to the end.
  await page.getByRole("button", { name: "Activity" }).click();
  await page.getByRole("button", { name: "Home" }).click();
  await expect.poll(() => scrollTop(page)).toBe(before);
  await page.getByRole("button", { name: "Latest" }).click();
  await expect.poll(() => gap(page)).toBeLessThan(3);
  await expect(core(page)).toHaveAttribute("data-status", "idle", { timeout: 30_000 });
});

test("scrolling up during a reply stops the following", async () => {
  const { page } = main;
  await page.locator("#composer").fill(LONG_MESSAGE);
  await page.locator("#composer").press("Enter");
  await expect(core(page)).toHaveAttribute("data-status", "executing");
  await page.waitForTimeout(1500);
  expect(await gap(page)).toBeLessThan(60);
  await page.locator(".messages").hover();
  await page.mouse.wheel(0, -300);
  await page.waitForTimeout(500);
  const held = await scrollTop(page);
  await page.waitForTimeout(1500);
  await expect(core(page)).toHaveAttribute("data-status", "executing");
  expect(await scrollTop(page)).toBe(held);
  await expect(core(page)).toHaveAttribute("data-status", "idle", { timeout: 30_000 });
});

test("drafts, search, rename, pin and delete", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "New conversation" }).click();
  await page.locator("#composer").fill("quokka facts");
  await page.locator("#composer").press("Enter");
  await expect(page.locator(".message.assistant .bubble")).toContainText("echo: quokka facts");
  await page.locator("#composer").fill("half-written");
  await page.locator(".conversation", { hasText: "race check" }).click();
  await expect(page.locator("#composer")).toHaveValue("");
  await page.locator(".conversation", { hasText: "quokka facts" }).click();
  await expect(page.locator("#composer")).toHaveValue("half-written");
  await page.locator("#composer").fill("");

  await page.keyboard.press("Control+K");
  await page.keyboard.type("QUOKKA");
  await expect(page.locator(".conversation")).toHaveCount(1);
  await page.keyboard.press("Escape");
  await expect.poll(() => page.locator(".conversation").count()).toBeGreaterThan(1);

  await page.locator(".conversation-row", { hasText: "quokka facts" }).hover();
  await page.getByRole("button", { name: "Rename quokka facts" }).click();
  await page.getByLabel("Chat title").fill("Marsupials");
  await page.keyboard.press("Enter");
  await expect(page.locator(".chat-head h1")).toHaveText("Marsupials");

  // A double click renames in place, from the menu and from the chat title.
  await page.locator(".conversation", { hasText: "Marsupials" }).dblclick();
  await page.getByLabel("Chat title").fill("Wombats");
  await page.keyboard.press("Enter");
  await expect(page.locator(".chat-head h1")).toHaveText("Wombats");
  await page.locator(".chat-head h1").dblclick();
  await page.getByLabel("Chat title").fill("Marsupials");
  await page.keyboard.press("Enter");
  await expect(page.locator(".conversation", { hasText: "Marsupials" })).toHaveCount(1);
  await page.locator(".conversation-row", { hasText: "Marsupials" }).hover();
  await page.getByRole("button", { name: "Pin Marsupials", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Pinned" })).toBeVisible();
  await page.locator(".conversation-row", { hasText: "Marsupials" }).hover();
  await page.getByRole("button", { name: "Delete Marsupials" }).click();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.locator(".conversation", { hasText: "Marsupials" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "What's on your mind?" })).toBeVisible();
});

test("replies render as formatted text, copy works, and markup stays inert", async () => {
  const { app, page } = main;
  await page.getByRole("button", { name: "New conversation" }).click();
  await page.getByText("Quick", { exact: true }).click();
  await page.locator("#composer").fill(`show formatting\n\n${FORMATTED.replace("| a | b |", "\n| a | b |").replace("<img", "\n<img").replace("![pic", "\n![pic")}`);
  await page.locator("#composer").press("Enter");
  await expect(core(page)).toHaveAttribute("data-status", "idle", { timeout: 30_000 });
  await page.waitForTimeout(1500);
  await expect(page.locator(".message.user"), "one Enter must send one message").toHaveCount(1);
  const reply = page.locator(".message.assistant .markdown");
  await expect(reply.locator("h1")).toHaveText("Heading");
  await expect(reply.locator("strong")).toHaveText("bold");
  await expect(reply.locator(".hljs-keyword").first()).toHaveText("def");
  await expect(reply.locator("table td").first()).toHaveText("1");
  await expect(reply.locator("img")).toHaveCount(0);
  await expect(reply).toContainText("[image: pic]");
  await expect(page.locator(".message-meta")).toContainText("Quick");
  // The owner's clipboard is put back afterwards.
  const saved = await app.evaluate(({ clipboard }) => clipboard.readText());
  await reply.getByRole("button", { name: "Copy code" }).click();
  await expect.poll(() => app.evaluate(({ clipboard }) => clipboard.readText())).toBe("def f(x):\n    return x + 1");
  await app.evaluate(({ clipboard }, text) => clipboard.writeText(text), saved);
  await page.waitForTimeout(700);
  await shot(page, "1080p-chat-formatted");
  await axe(page, "conversation");

  await page.getByRole("button", { name: "Ask again for a different answer" }).click();
  await expect(page.locator(".message.user")).toHaveCount(2);
  await expect(core(page)).toHaveAttribute("data-status", "idle", { timeout: 30_000 });
  await page.getByText("Balanced", { exact: true }).click();
});

test("Stop cancels the run and the core shows stopped", async () => {
  const { page } = main;
  await startLongRun(page);
  await page.getByTestId("stop-all").click();
  await expect(core(page)).toHaveAttribute("data-status", "stopped");
  await expect(page.getByText(/Stopped: 1 run\(s\) cancelled/)).toBeVisible();
  await expect(page.locator(".run-status.cancelled").last()).toBeVisible();
  await shot(page, "1080p-home-stopped");
  await expect(core(page)).toHaveAttribute("data-status", "idle", { timeout: 15_000 });
});

test("Ctrl+Shift+S stops from the keyboard", async () => {
  const { page } = main;
  await startLongRun(page);
  await page.keyboard.press("Control+Shift+S");
  await expect(core(page)).toHaveAttribute("data-status", "stopped");
  await expect(core(page)).toHaveAttribute("data-status", "idle", { timeout: 15_000 });
});

/** The largest difference in any colour of any pixel, 0 to 255. Compositing alone can round by one. */
async function difference(page: Page, a: Buffer, b: Buffer): Promise<number> {
  return page.evaluate(async (images) => {
    const [x, y] = await Promise.all(
      images.map(async (text) => {
        const bitmap = await createImageBitmap(new Blob([Uint8Array.from(atob(text), (c) => c.charCodeAt(0))]));
        const ctx = new OffscreenCanvas(bitmap.width, bitmap.height).getContext("2d");
        ctx?.drawImage(bitmap, 0, 0);
        return ctx?.getImageData(0, 0, bitmap.width, bitmap.height).data ?? new Uint8ClampedArray();
      }),
    );
    if (!x || !y || x.length !== y.length) return 255;
    return x.reduce((max, v, i) => Math.max(max, Math.abs(v - (y[i] ?? 0))), 0);
  }, [a.toString("base64"), b.toString("base64")]);
}

test("reduced motion holds the core still; full motion animates", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Settings" }).click();
  await page.locator("#motion").selectOption("reduced");
  await page.getByRole("button", { name: "Home" }).click();
  await expect(core(page)).toHaveAttribute("data-motion", "reduced");
  // Wait for the first frame after mounting, then the image must stay identical.
  const canvas = core(page).locator("canvas");
  await expect
    .poll(async () => difference(page, await canvas.screenshot(), await canvas.screenshot()), { intervals: [300] })
    .toBeLessThan(3);
  const a = await canvas.screenshot();
  await page.waitForTimeout(2500);
  const b = await canvas.screenshot();
  expect(await difference(page, a, b), "reduced motion frame changed while idle").toBeLessThan(3);

  await page.getByRole("button", { name: "Settings" }).click();
  await page.locator("#motion").selectOption("full");
  await page.getByRole("button", { name: "Home" }).click();
  await expect(core(page)).toHaveAttribute("data-motion", "full");
  await page.waitForTimeout(500);
  const c = await core(page).locator("canvas").screenshot();
  await page.waitForTimeout(1500);
  const d = await core(page).locator("canvas").screenshot();
  expect(await difference(page, c, d), "full motion frame did not change").toBeGreaterThan(10);
});

test("the brain fills the right half, turns, zooms, resets and explains its regions", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Home" }).click();
  const tile = page.locator(".brain-tile");
  const box = await tile.boundingBox();
  if (!box) throw new Error("no brain tile");
  const view = await page.evaluate(() => ({ w: innerWidth, h: innerHeight }));
  expect(box.x).toBeGreaterThan(view.w * 0.48);
  expect(box.y).toBeLessThan(view.h * 0.2);
  // Chats, conversation and brain share the width, so the tile takes about a sixth of the window.
  expect((box.width * box.height) / (view.w * view.h)).toBeGreaterThan(0.15);
  await expect(page.locator(".home-main canvas")).toHaveCount(0);

  // Reduced motion, so that only the owner's input can change the picture.
  await page.getByRole("button", { name: "Settings" }).click();
  await page.locator("#motion").selectOption("reduced");
  await page.getByRole("button", { name: "Home" }).click();
  const at = () => page.locator(".hub", { hasText: "Model" }).evaluate((el) => (el as HTMLElement).style.transform);
  await expect.poll(at).not.toBe("");
  await page.waitForTimeout(500);
  const home = await at();
  await page.mouse.move(box.x + 40, box.y + box.height - 60);
  await page.mouse.down();
  await page.mouse.move(box.x + 180, box.y + box.height - 90, { steps: 5 });
  await page.mouse.up();
  await expect.poll(at).not.toBe(home);
  await page.getByRole("button", { name: "Reset brain view" }).click();
  await expect.poll(at).toBe(home);
  await page.mouse.move(box.x + 40, box.y + box.height - 60);
  await page.mouse.wheel(0, -400);
  await expect.poll(at).not.toBe(home);
  await page.getByRole("button", { name: "Reset brain view" }).click();
  await tile.focus();
  await page.keyboard.press("ArrowRight");
  await expect.poll(at).not.toBe(home);
  await page.locator(".hub", { hasText: "Database" }).click();
  await expect(page.locator(".hub-detail")).toContainText("Postgres");
  await page.locator(".hub", { hasText: "Database" }).click();
  await page.getByRole("button", { name: "Settings" }).click();
  await page.locator("#motion").selectOption("full");
});

test("every screen renders and passes accessibility checks", async () => {
  const { page } = main;
  for (const name of ["Home", "Tasks", "Memory", "Activity", "Approvals", "Permissions", "Settings"]) {
    const nav = page.getByRole("navigation", { name: "Screens" }).getByRole("button", { name: new RegExp(`^${name}\\b`) });
    await nav.click();
    await expect(nav).toHaveAttribute("aria-current", "page");
    await page.waitForTimeout(300);
    await shot(page, `1080p-${name.toLowerCase()}`);
    await axe(page, name);
  }
});

test("the ambient orb opens, mirrors state and closes", async () => {
  const { app, page } = main;
  await page.getByRole("button", { name: "Settings" }).click();
  const opened = app.waitForEvent("window");
  await page.getByLabel("Ambient orb").check();
  const orb = await opened;
  expect(orb.url()).toContain("#orb");
  await expect(orb.getByTestId("core-stage")).toHaveAttribute("data-status", "idle");
  await orb.waitForTimeout(1200);
  await shot(orb, "orb-idle");
  await axe(orb, "orb");
  await page.getByLabel("Ambient orb").uncheck();
  await expect.poll(() => app.windows().length).toBe(1);
});

test("150% scaling at 1920x1080 keeps the layout usable", async () => {
  const scaled = await launchDesktop(api, { scale: 1.5 });
  try {
    await setContentPixels(scaled.app, 1920, 1080, 1.5);
    const { page } = scaled;
    await expect(core(page)).toHaveAttribute("data-status", "idle");
    expect(await page.evaluate(() => devicePixelRatio)).toBe(1.5);
    await page.waitForTimeout(1200);
    await shot(page, "150pct-home");
    for (const name of ["Tasks", "Activity", "Settings"]) {
      await page.getByRole("button", { name, exact: true }).click();
      await page.waitForTimeout(300);
      await shot(page, `150pct-${name.toLowerCase()}`);
    }
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
    expect(overflow, "horizontal overflow at 150%").toBe(false);
  } finally {
    await scaled.app.close();
  }
});

test("native resolution: maximized on the primary display", async () => {
  const { app, page } = main;
  const size = await app.evaluate(({ BrowserWindow, screen }) => {
    BrowserWindow.getAllWindows()[0]?.maximize();
    const d = screen.getPrimaryDisplay();
    return { w: d.size.width * d.scaleFactor, h: d.size.height * d.scaleFactor, scale: d.scaleFactor };
  });
  await page.getByRole("button", { name: "Home" }).click();
  await page.waitForTimeout(1500);
  await shot(page, `native-${size.w}x${size.h}-home`);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(overflow, "horizontal overflow when maximized").toBe(false);
  await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.unmaximize());
});

test("killing the API shows disconnected", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Home" }).click();
  api.kill();
  await expect(core(page)).toHaveAttribute("data-status", "disconnected", { timeout: 20_000 });
  await page.waitForTimeout(1200);
  await shot(page, "1080p-home-disconnected");
});
