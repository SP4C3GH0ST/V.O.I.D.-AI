import { expect, test } from "@playwright/test";
import { launchDesktop, openSteps, shot, TestApi, type Desktop } from "./harness";

// Tasks asked for in chat, with the real local model, the real web and real Office windows. Run with VOID_LIVE=1.
test.skip(process.env.VOID_LIVE !== "1", "live assistant test; set VOID_LIVE=1");
test.describe.configure({ mode: "serial" });
test.setTimeout(6 * 60_000);

const api = new TestApi(8777, "assistant");
let desktop: Desktop;

test.beforeAll(async () => {
  // From a hard drive the model alone takes minutes.
  test.setTimeout(10 * 60_000);
  await api.start();
  await api.warmed();
  desktop = await launchDesktop(api);
  await desktop.app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.setContentSize(1600, 1000));
});

test.afterAll(async () => {
  await desktop?.app.close();
  await api.stop();
});

async function ask(text: string) {
  const { page } = desktop;
  await page.getByRole("button", { name: "New conversation" }).click();
  await expect(page.locator(".message")).toHaveCount(0);
  await page.locator("#composer").fill(text);
  await page.locator("#composer").press("Enter");
  const reply = page.locator(".message.assistant").last();
  await expect(reply.locator(".trail-head")).toBeVisible({ timeout: 120_000 });
  await expect(page.getByTestId("core-stage")).toHaveAttribute("data-status", "idle", { timeout: 240_000 });
  return reply;
}

test("a spreadsheet asked for in chat is made, shown with its location and can be opened", async () => {
  const reply = await ask("Make a spreadsheet of a monthly budget: income 5000, rent 2000, food 1000, and what is left over.");
  await openSteps(reply);
  await expect(reply.locator(".step.ok").first()).toBeVisible();
  await expect(reply.locator(".file-chip")).toContainText(".xlsx");
  await expect(reply.locator(".file-chip").getByRole("button", { name: /^Open/ })).toBeEnabled();
  await shot(desktop.page, "assistant-spreadsheet");
});

test("a screenshot asked for in chat appears in the reply", async () => {
  const reply = await ask("Take a screenshot of my screen.");
  const img = reply.locator(".shot img");
  await expect(img).toBeVisible({ timeout: 20_000 });
  expect(await img.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBeGreaterThan(400);
  await shot(desktop.page, "assistant-screenshot");
});

test("a question about current events is answered with web sources", async () => {
  const reply = await ask("Search the web: what are the latest AI news stories this week?");
  await reply.locator(".sources summary").click();
  await expect(reply.locator(".sources a").first()).toHaveAttribute("href", /^https:\/\//);
  await shot(desktop.page, "assistant-web");
});
