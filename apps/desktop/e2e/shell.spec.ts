import { expect, test, type Page } from "@playwright/test";
import { apiPost, launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// The frame around everything: the bar that moves the window, bell and inbox, the status strip, and the artifact pane.
test.describe.configure({ mode: "serial" });

const api = new TestApi(8787);
let main: Desktop;

const outer = () => main.app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().find((w) => !w.webContents.getURL().includes("#orb"))!.getBounds());
const pane = (page: Page) => page.getByRole("complementary", { name: "Artifact" });

/** What sticks out of the window at the right. */
const outside = (page: Page) =>
  page.evaluate(() =>
    Array.from(document.querySelectorAll(".artifact-pane, .artifact-acts, .home-main, .composer, .tasks-screen, .brain-panel, .status-right, .topbar .stop"))
      .filter((el) => el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().right > innerWidth + 1)
      .map((el) => el.className),
  );

test.beforeAll(async () => {
  await api.start();
  main = await launchDesktop(api);
  await setContentPixels(main.app, 1366, 768);
  const plan = await apiPost<{ id: string }>(api, "/v1/projects/demo-report", {
    topic: "tide pools",
    depth: "brief",
    saves: ["artifact", "ppt", "docx", "sheet", "pdf"],
  });
  await apiPost(api, `/v1/projects/${plan.id}/activate`);
  await apiPost(api, `/v1/projects/${plan.id}/runs`);
});

test.afterAll(async () => {
  await main?.app.close();
  await api.stop();
});

test("the bar moves the window, its buttons do not, and the strips cannot be selected", async () => {
  const { page } = main;
  const region = (selector: string) =>
    page.locator(selector).first().evaluate((el) => getComputedStyle(el).getPropertyValue("-webkit-app-region") || getComputedStyle(el).getPropertyValue("app-region"));
  expect(await region(".topbar")).toBe("drag");
  for (const button of [".app-menu button", ".notice-bell-btn", ".topbar .stop"]) expect(await region(button)).toBe("no-drag");
  expect(await region(".pills")).not.toBe("no-drag");
  await page.keyboard.press("Control+A");
  const copied = await page.evaluate(() => String(getSelection()));
  await page.evaluate(() => getSelection()?.removeAllRanges());
  for (const word of ["Tokens", "Notifs", "database", "Idle", "Settings", "New chat"]) expect(copied).not.toContain(word);
});

test("a right click offers copy and paste", async () => {
  const { app, page } = main;
  await app.evaluate(({ Menu }) => {
    const seen = ((globalThis as unknown as { __menus: string[][] }).__menus = []) as string[][];
    Menu.prototype.popup = function (this: Electron.Menu) {
      seen.push(this.items.filter((i) => i.type !== "separator" && i.enabled).map((i) => i.label || (i.role ?? "")));
    };
  });
  const menus = () => app.evaluate(() => (globalThis as unknown as { __menus: string[][] }).__menus);
  await page.locator("#composer").fill("words to copy");
  await page.locator("#composer").selectText();
  await page.locator("#composer").click({ button: "right", position: { x: 30, y: 20 } });
  await expect.poll(async () => (await menus()).at(-1)?.join(" ").toLowerCase() ?? "").toMatch(/cut.*copy.*paste/);
  await page.locator("#composer").fill("");
});

test("the inbox opens a finished file in the pane, and the window makes room for it", async () => {
  const { page } = main;
  await setContentPixels(main.app, 1100, 700);
  await page.waitForTimeout(300);
  const before = await outer();
  await expect(page.locator(".status-bar").getByRole("button", { name: /Inbox [1-9]/ })).toBeVisible({ timeout: 60_000 });
  await page.locator(".status-bar").getByRole("button", { name: /Inbox/ }).click();
  const inbox = page.getByRole("dialog", { name: "Inbox" });
  await expect(inbox).toContainText("Tide pools task is finished");
  await shot(page, "shell-inbox");
  await inbox.getByRole("button", { name: /Artifact/ }).click();
  await expect(inbox).toHaveCount(0);
  await expect(page.frameLocator(".artifact-stage iframe").getByRole("heading", { level: 1 })).toContainText(/tide pools/i);
  await expect.poll(async () => (await outer()).width).toBeGreaterThan(before.width);
  await page.waitForTimeout(500);
  expect(await outside(page)).toEqual([]);
  await shot(page, "shell-pane-chat");
  // Chat, then the pane, then the persona, from left to right.
  const at = async (selector: string) => (await page.locator(selector).boundingBox())!.x;
  const widths = await page.evaluate(() => innerWidth);
  expect(await at(".home-main")).toBeLessThan(await at(".artifact-pane"));
  if (widths > 1180) expect(await at(".artifact-pane")).toBeLessThan(await at(".brain-panel"));
  for (const [w, h] of [[1920, 1060], [1500, 860], [1280, 720], [1090, 660]] as const) {
    await setContentPixels(main.app, w, h);
    await page.waitForTimeout(400);
    expect(await outside(page), `${w} by ${h}`).toEqual([]);
    const box = await page.locator(".artifact-pane").boundingBox();
    expect(box!.width).toBeGreaterThanOrEqual(379);
    expect((await page.locator(".home-main").boundingBox())!.width).toBeGreaterThanOrEqual(379);
    await shot(page, `shell-pane-chat-${w}`);
  }
  await pane(page).getByRole("button", { name: "Fill the window" }).click();
  await shot(page, "shell-pane-full");
  await pane(page).getByRole("button", { name: "Smaller" }).click();
  await pane(page).getByRole("button", { name: "Close the artifact" }).click();
  await expect(pane(page)).toHaveCount(0);
});

test("slides, documents, workbooks and PDFs are drawn beside the tasks", async () => {
  const { page } = main;
  await setContentPixels(main.app, 1720, 940);
  await page.getByRole("button", { name: "Tasks", exact: true }).click();
  const task = page.getByRole("article", { name: "Tide pools task" });
  if (!(await task.getByRole("button", { name: /^Show / }).count())) await task.getByRole("button", { name: "Details" }).click();
  const stage = page.frameLocator(".artifact-stage iframe");
  for (const ending of ["pptx", "docx", "xlsx", "pdf"]) {
    await task.getByRole("button", { name: new RegExp(`^Show .*\\.${ending}$`) }).click();
    await expect(page.locator(".artifact-loading")).toHaveCount(0, { timeout: 30_000 });
    // A PDF is shown as it prints: one picture for every page.
    if (ending === "pdf") await expect(stage.locator("img").first()).toBeVisible({ timeout: 30_000 });
    else await expect(stage.locator("body")).toContainText(/tide pools/i, { timeout: 30_000 });
    await page.waitForTimeout(400);
    await shot(page, `shell-pane-${ending}`);
  }
  expect(await outside(page)).toEqual([]);
  await expect(page.getByRole("tab", { name: "Presentation" })).toBeVisible();
  await pane(page).getByRole("button", { name: "Close the artifact" }).click();
});

test("bell, inbox and chats open from the status strip, and both lists can be cleared", async () => {
  const { page } = main;
  const strip = page.locator(".status-bar");
  await strip.getByRole("button", { name: /Notifs/ }).click();
  await expect(page.getByRole("dialog", { name: "Notifications" })).toBeVisible();
  await strip.getByRole("button", { name: /Inbox/ }).click();
  await expect(page.getByRole("dialog", { name: "Notifications" })).toHaveCount(0);
  const inbox = page.getByRole("dialog", { name: "Inbox" });
  await inbox.getByRole("button", { name: "Clear" }).click();
  await expect(inbox).toContainText("Nothing here");
  await expect(strip.getByRole("button", { name: "Inbox 0" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(inbox).toHaveCount(0);
  await expect(strip.getByRole("button", { name: /Tasks|Waiting/ })).toHaveCount(0);
  await strip.getByRole("button", { name: /Chats/ }).click();
  await expect(page.getByRole("heading", { name: /^What's on your mind/ })).toBeVisible();
});

test("closing the window ends the program, also with the small brain open", async () => {
  const { app, page } = await launchDesktop(api);
  const small = app.waitForEvent("window");
  await page.evaluate(() => (window as unknown as { void: { setOrb(on: boolean): Promise<unknown> } }).void.setOrb(true));
  await (await small).waitForLoadState();
  // Without this, an error shows a message box, and the program waits behind it until somebody presses OK.
  await app.evaluate(() => void process.on("uncaughtException", (error) => process.stderr.write(`UNCAUGHT ${error}\n`)));
  const program = app.process();
  let errors = "";
  program.stderr?.on("data", (part: Buffer) => (errors += part.toString()));
  const ended = new Promise<boolean>((resolve) => {
    program.once("exit", () => resolve(true));
    setTimeout(() => resolve(false), 15_000);
  });
  await app
    .evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().find((w) => !w.webContents.getURL().includes("#orb"))!.close())
    .catch(() => undefined);
  expect(await ended).toBe(true);
  expect(errors.split("\n").filter((line) => line.startsWith("UNCAUGHT"))).toEqual([]);
});
