import { expect, test, type Page } from "@playwright/test";
import { apiPost, launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// Every tab at every window size: nothing is cut off at the side, and no two buttons lie on top of each other.
test.describe.configure({ mode: "serial" });

const api = new TestApi();
let main: Desktop;

const SIZES = [
  [1920, 1080],
  [1366, 728],
  [1000, 600],
] as const;
const TABS = ["Tasks", "Memory", "Activity", "Approvals", "Permissions", "Settings"] as const;

/** What sticks out of the page at the right, and which buttons overlap. */
function untidy(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const screen = document.querySelector(".screen");
    if (!screen) return ["no page"];
    const right = screen.getBoundingClientRect().right;
    const found: string[] = [];
    const name = (el: Element) => `${el.tagName.toLowerCase()}.${el.className} "${(el.textContent ?? "").trim().slice(0, 30)}"`;
    for (const el of Array.from(screen.querySelectorAll("button, input, select, textarea, h1, h2, td, th, p"))) {
      const r = el.getBoundingClientRect();
      if (r.width > 1 && r.right > right + 1) found.push(`cut off: ${name(el)}`);
    }
    const buttons = Array.from(screen.querySelectorAll("button")).map((el) => ({ el, r: el.getBoundingClientRect() }));
    buttons.forEach((a, i) => {
      for (const b of buttons.slice(i + 1)) {
        if (a.el.contains(b.el) || a.r.width < 2 || b.r.width < 2) continue;
        const wide = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
        const high = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
        if (wide > 2 && high > 2) found.push(`overlap: ${name(a.el)} and ${name(b.el)}`);
      }
    });
    return found;
  });
}

test.beforeAll(async () => {
  await api.start();
  main = await launchDesktop(api);
  for (const [content, kind, scope] of [
    ["The owner likes short answers with the main point first", "preference", "global"],
    ["The workshop is on the second floor and the spare key hangs behind the door of the small storage room", "fact", "home"],
    ["Reports are saved as Word documents", "decision", "global"],
  ]) {
    await apiPost(api, "/v1/memories", { content, kind, scope, privacy: "private", source: "owner" });
  }
  for (const file of ["notes/first.txt", "notes/a-longer-name-for-a-note-about-the-garden.txt"]) {
    await apiPost(api, "/v1/tools/preview", { tool: "windows.open_notepad", args: { path: file, text: "written by the tabs test" } });
  }
  const plan = await apiPost<{ id: string }>(api, "/v1/projects/demo-report", { topic: "tide pools", depth: "brief" });
  await apiPost(api, `/v1/projects/${plan.id}/activate`);
});

test.afterAll(async () => {
  await main?.app.close();
  await api.stop();
});

for (const [width, height] of SIZES) {
  test(`every tab is tidy at ${width} by ${height}`, async () => {
    const { page } = main;
    await setContentPixels(main.app, width, height);
    for (const tab of TABS) {
      await page.getByRole("button", { name: tab, exact: true }).click();
      await expect(page.getByRole("heading", { name: tab, level: 1 })).toBeVisible();
      await page.waitForTimeout(400);
      expect.soft(await untidy(page), `${tab} at ${width} by ${height}`).toEqual([]);
      await shot(page, `tab-${tab.toLowerCase()}-${width}`);
      const screen = page.locator(".screen");
      const parts = await screen.evaluate((el) => Math.min(6, Math.ceil(el.scrollHeight / el.clientHeight)));
      for (let part = 1; part < parts; part++) {
        await screen.evaluate((el, n) => el.scrollTo(0, n * el.clientHeight), part);
        await shot(page, `tab-${tab.toLowerCase()}-${width}-${part + 1}`);
      }
    }
  });
}
