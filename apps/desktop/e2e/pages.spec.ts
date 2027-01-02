import { expect, test } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { apiPost, launchDesktop, shot, TestApi, type Desktop } from "./harness";

// The Memory and Permissions pages: a category that is clicked shows what is in it, and nothing else goes away.
test.describe.configure({ mode: "serial" });

const local = fs.mkdtempSync(path.join(os.tmpdir(), "void-e2e-local-"));
// Its own folder for grants, so the owner's are never read or changed.
const api = new TestApi(8775, "fixture", { env: { LOCALAPPDATA: local } });
let main: Desktop;

test.beforeAll(async () => {
  await api.start();
  main = await launchDesktop(api);
  for (const [content, kind, scope] of [
    ["Answer in short sentences", "preference", "learning"],
    ["The workshop is on the second floor", "fact", "home"],
    ["Speak a little slower in the evening", "preference", "voice"],
    ["Reports are saved as Word documents", "decision", "home"],
  ]) {
    await apiPost(api, "/v1/memories", { content, kind, scope, privacy: "private", source: "owner" });
  }
});

test.afterAll(async () => {
  await main?.app.close();
  await api.stop();
});

test("a memory category shows its memories below, also after the speech list", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Memory", exact: true }).click();
  const kinds = page.getByRole("group", { name: "Memory classifications" });
  // The folders come from a second request, a moment after the memories.
  await expect(kinds.getByRole("button", { name: "voice (1)" })).toBeVisible();
  const names = await kinds.getByRole("button").allTextContents();
  expect(names).toEqual(expect.arrayContaining(["All (4)", "preference (2)", "home (2)", "voice (1)"]));

  await page.getByRole("tab", { name: /^Speech/ }).click();
  await expect(page.getByRole("cell", { name: "Speak a little slower in the evening" })).toBeVisible();
  // The categories stay where they are.
  expect(await kinds.getByRole("button").allTextContents()).toEqual(names);
  await shot(page, "memory-speech");

  await kinds.getByRole("button", { name: "home (2)" }).click();
  const list = page.getByRole("region", { name: "Stored memories" });
  await expect(list.locator("tbody tr")).toHaveCount(2);
  await kinds.getByRole("button", { name: "fact (1)" }).click();
  await expect(list.locator("tbody tr")).toHaveCount(1);
  await expect(list).toContainText("The workshop is on the second floor");
  expect(await kinds.getByRole("button").allTextContents()).toEqual(names);
  await shot(page, "memory-category");

  await page.getByRole("button", { name: "Remember something" }).click();
  await page.locator("#mem-content").fill("The garden gate needs oil");
  await page.getByRole("button", { name: "Save memory" }).click();
  await expect(kinds.getByRole("button", { name: "All (5)" })).toBeVisible();
});

test("an app category shows only its apps, and Allow all asks once", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Permissions", exact: true }).click();
  const kinds = page.getByRole("group", { name: "App categories" });
  await expect(kinds.getByRole("button", { name: /^Everyday apps/ })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("button", { name: /^Allow (Everyday|Lifestyle)/ })).toHaveCount(0);
  const every = await page.locator(".perm-app-list li").count();
  await shot(page, "permissions-all");

  await kinds.getByRole("button", { name: /^Everyday apps/ }).click();
  const rows = page.locator(".perm-app-list li");
  const count = await rows.count();
  expect(count).toBeGreaterThan(0);
  expect(count).toBeLessThan(every);
  await expect(rows.filter({ hasText: "Notepad" }).first()).toBeVisible();
  // Showing a category allows nothing by itself.
  await expect(page.locator(".perm-app-list li.granted")).toHaveCount(0);

  await page.getByRole("button", { name: `Allow all (${count})` }).click();
  await expect(page.locator(".perm-app-list li.granted")).toHaveCount(0);
  await page.getByRole("button", { name: `Yes, allow these ${count}` }).click();
  await expect(page.locator(".perm-app-list li.granted")).toHaveCount(count, { timeout: 30_000 });
  await shot(page, "permissions-category");
  expect(fs.existsSync(path.join(local, "VOID", "access-grants.json"))).toBe(true);
});
