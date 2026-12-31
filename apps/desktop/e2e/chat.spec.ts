import { expect, test, type Page } from "@playwright/test";
import { launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// The chat itself: the opening screen, how a reply comes about, quick answers, and a task set up by talking.
test.describe.configure({ mode: "serial" });

const api = new TestApi();
let main: Desktop;

const newest = (page: Page) => page.locator(".message.assistant").last();
const send = async (page: Page, text: string) => {
  await page.locator("#composer").fill(text);
  await page.locator("#composer").press("Enter");
};

test.beforeAll(async () => {
  await api.start();
  main = await launchDesktop(api);
  await setContentPixels(main.app, 1680, 860);
});

test.afterAll(async () => {
  await main?.app.close();
  await api.stop();
});

test("a new chat greets, and only the ideas below the message box scroll", async () => {
  const { app, page } = main;
  const heading = page.getByRole("heading", { name: /^What's on your mind (this (morning|afternoon|evening)|tonight)\?$/ });
  await expect(heading).toBeVisible();
  await expect(page.locator(".greeting")).toContainText(/^Good (morning|afternoon|evening)/);
  for (const [w, h] of [[1920, 1080], [1680, 860], [1366, 728], [1100, 640]] as const) {
    await setContentPixels(app, w, h);
    await page.waitForTimeout(500);
    await shot(page, `chat-new-${w}x${h}`);
    await expect(page.locator("#composer")).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole("button", { name: "Send" })).toBeInViewport({ ratio: 1 });
  }
  const more = page.locator(".home-empty-more");
  const before = [await heading.boundingBox(), await page.locator(".composer").boundingBox()];
  await more.hover();
  await page.mouse.wheel(0, 400);
  await expect.poll(() => more.evaluate((el) => el.scrollTop)).toBeGreaterThan(20);
  expect([await heading.boundingBox(), await page.locator(".composer").boundingBox()]).toEqual(before);
  await setContentPixels(app, 1680, 860);
});

test("a reply shows its work live, folds it away, and offers quick answers", async () => {
  const { page } = main;
  await send(page, "show the steps");
  const reply = newest(page);
  await expect(reply.locator(".trail.live")).toBeVisible();
  await expect(reply.locator(".thought-text")).toContainText("The owner wants");
  await shot(page, "chat-steps-thinking");
  await expect(reply.locator(".step.running")).toContainText("Searching the web");
  await expect(reply.locator(".step.ok").first()).toContainText("panels.example");
  await expect(reply.locator(".step.failed")).toContainText("The page did not answer");
  await shot(page, "chat-steps-live");
  const head = reply.locator(".trail-head");
  await expect(head).toHaveAttribute("aria-expanded", "false", { timeout: 20_000 });
  await expect(head).toContainText("Searched the web, read a page and ran code");
  await expect(reply.locator(".step")).toHaveCount(0);
  await expect(reply.locator(".markdown strong")).toHaveText("What matters");
  await expect(reply.locator(".markdown.live")).toHaveCount(0);
  await expect(reply.getByRole("button", { name: "Yes, as a note" })).toBeVisible();
  await shot(page, "chat-steps-done");

  await head.click();
  await expect(reply.locator(".step")).toHaveCount(4);
  await reply.getByRole("button", { name: /Ran code/ }).click();
  await expect(reply.locator(".step-output")).toHaveText("42");
  await expect(reply.locator(".trail-note")).toHaveText("I read the best one.");
  await page.waitForTimeout(400);
  await shot(page, "chat-steps-opened");

  await reply.getByRole("button", { name: "Yes, as a note" }).click();
  await expect(page.locator(".message.user").last()).toContainText("Yes, as a note");
  await expect(page.getByRole("group", { name: "Quick answers" })).toHaveCount(0);
  await expect(newest(page).locator(".markdown")).toContainText("echo: Yes, as a note");
});

test("Latest sits above the message box", async () => {
  const { page } = main;
  await send(page, Array.from({ length: 200 }, (_, i) => `line ${i}`).join("\n\n"));
  await expect(newest(page).locator(".markdown")).toContainText("line 199", { timeout: 40_000 });
  await expect(newest(page).locator(".message-meta")).toBeVisible();
  await page.locator(".messages").hover();
  await page.mouse.wheel(0, -900);
  const latest = page.getByRole("button", { name: "Latest" });
  await expect(latest).toBeVisible();
  await page.waitForTimeout(300);
  const [button, box] = [await latest.boundingBox(), await page.locator(".composer").boundingBox()];
  expect(button!.y + button!.height).toBeLessThanOrEqual(box!.y);
  await shot(page, "chat-latest");
  await latest.click();
  await expect(latest).toHaveCount(0);
});

test("a task is set up by answering one question at a time", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "New conversation" }).click();
  await page.getByRole("button", { name: /^Schedule a task/ }).click();
  await expect(newest(page)).toContainText(/topic/i);
  await send(page, "tide pools");
  const card = page.locator(".task-live");
  const quick = page.getByRole("group", { name: "Quick answers" });
  const asked: string[] = [];
  for (let i = 0; i < 12; i++) {
    // The line under a reply appears when it is finished; its quick answers come with it.
    await expect(newest(page).locator(".message-meta")).toBeVisible();
    if (await card.count()) break;
    asked.push((await newest(page).locator(".markdown").textContent()) ?? "");
    if (i === 2) await shot(page, "chat-task-question");
    const users = await page.locator(".message.user").count();
    await quick.getByRole("button").first().click();
    await expect(page.locator(".message.user")).toHaveCount(users + 1);
  }
  expect(asked.length, asked.join("\n")).toBeGreaterThan(3);
  await expect(card).toBeVisible();
  await shot(page, "chat-task-running");
  await expect(card.locator(".task-live-state")).toHaveText("Done", { timeout: 60_000 });
  await expect(card.getByRole("button", { name: "Run again" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Project runs" })).toHaveCount(0);
  await page.waitForTimeout(300);
  await shot(page, "chat-task-done");
});
