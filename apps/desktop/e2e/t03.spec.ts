import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// T03 (UI part): approval-gated tools, tamper denial, revoke, voice mute wiring and the brain's approval state.
// The gate's Notepad/filesystem/voice-round-trip behaviours are covered in tests/integration/test_phase3.py.
test.describe.configure({ mode: "serial" });

const api = new TestApi();
let main: Desktop;

const core = (page: Page) => page.getByTestId("core-stage");

/** Raw request that reports HTTP failures instead of throwing (apiPost throws on any non-2xx). */
async function raw(path: string, method: "POST" | "GET", body?: unknown): Promise<{ status: number; json: any }> {
  const r = await fetch(`${api.url}${path}`, {
    method,
    headers: { Authorization: `Bearer ${api.token}`, "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  return { status: r.status, json: r.status === 204 ? null : await r.json().catch(() => null) };
}

const NOTEPAD = { tool: "windows.open_notepad", args: { path: "notes/ui-check.txt", text: "written by the T03 UI test" } };
const SHEET = {
  tool: "files.write_spreadsheet",
  args: { path: "data/ui.xlsx", sheet: "Items", headers: ["Item", "Qty"], rows: [["Apples", 3]] },
};

async function approvedViaApi(payload: unknown): Promise<string> {
  const preview = await raw("/v1/tools/preview", "POST", payload);
  expect(preview.status).toBe(200);
  const id = preview.json.approval.id as string;
  expect((await raw(`/v1/approvals/${id}/decide`, "POST", { approve: true })).status).toBe(200);
  return id;
}

async function axe(page: Page, label: string): Promise<void> {
  const result = await new AxeBuilder({ page }).setLegacyMode(true).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  const blocking = result.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(blocking.map((v) => v.id), `accessibility violations on ${label}`).toEqual([]);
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

test("a pending approval puts the brain into its approval state", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Home" }).click();
  await expect(core(page)).toHaveAttribute("data-status", "idle");
  const preview = await raw("/v1/tools/preview", "POST", NOTEPAD);
  expect(preview.status).toBe(200);
  await expect(core(page)).toHaveAttribute("data-status", "approval", { timeout: 10_000 });
  await expect(page.locator(".core-caption")).toContainText("approval needed");
  const denied = await raw(`/v1/approvals/${preview.json.approval.id}/decide`, "POST", { approve: false });
  expect(denied.status).toBe(200);
  await expect(core(page)).toHaveAttribute("data-status", "idle", { timeout: 10_000 });
});

test("the Tools screen previews, approves and executes a verified Notepad write", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Tools" }).click();
  await expect(page.getByRole("heading", { name: "Tools" })).toBeVisible();
  await page.getByText("Manual tools:").click();
  await page.getByRole("button", { name: "Preview Notepad" }).click();
  await expect(page.getByText(/notes\/hello\.txt/)).toBeVisible();
  await expect(page.getByText("approval: pending")).toBeVisible();
  const noteCard = page.locator("section", {
    has: page.getByRole("heading", { name: "Open a note in Notepad" }),
  });
  await noteCard.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByText("approval: approved")).toBeVisible();
  await noteCard.getByRole("button", { name: "Execute", exact: true }).click();
  await expect(noteCard.getByText(/Verified/)).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(800);
  await shot(page, "1080p-tools");
  await axe(page, "tools");
});

test("the spreadsheet flow verifies through the UI", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Preview spreadsheet" }).click();
  const sheetCard = page.locator("section", {
    has: page.getByRole("heading", { name: "Write a spreadsheet" }),
  });
  await sheetCard.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByText("approval: approved")).toBeVisible();
  await sheetCard.getByRole("button", { name: "Execute", exact: true }).click();
  await expect(sheetCard.getByText(/verified it by reopening/)).toBeVisible({ timeout: 20_000 });
});

test("changed arguments after approval are denied and the approval is invalidated", async () => {
  const { page } = main;
  const id = await approvedViaApi(SHEET);
  const tampered = { ...SHEET, args: { ...SHEET.args, rows: [["Evil", 99]] }, approval_id: id };
  expect((await raw("/v1/tools/execute", "POST", tampered)).status).toBe(409);
  await page.getByRole("button", { name: "Approvals" }).click();
  await expect(page.getByText("denied", { exact: true }).first()).toBeVisible({ timeout: 10_000 });
  await shot(page, "1080p-approvals");
  await axe(page, "approvals");
});

test("an approved action can be revoked before it runs", async () => {
  const { page } = main;
  const id = await approvedViaApi(NOTEPAD);
  await page.getByRole("button", { name: "Home" }).click();
  await page.getByRole("button", { name: "Approvals" }).click();
  const row = page
    .locator("tr", { hasText: "ui-check.txt" })
    .filter({ has: page.getByRole("button", { name: "Revoke" }) });
  await expect(row).toContainText("approved");
  await row.getByRole("button", { name: "Revoke" }).click();
  await expect(
    page.locator("tr", { hasText: "ui-check.txt" }).filter({ hasText: "revoked" }),
  ).toBeVisible({ timeout: 10_000 });
  expect((await raw("/v1/tools/execute", "POST", { ...NOTEPAD, approval_id: id })).status).toBe(409);
});

test("Settings offer voice setup, low power and private notifications, and low power really switches", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Settings" }).click();
  await expect(page.getByTestId("voice-setup")).toContainText("does not listen while it is talking");
  await expect(page.getByRole("button", { name: /Start voice setup/ })).toBeVisible();
  // Other voices appear only after the owner has been taught.
  await expect(page.getByTestId("voice-others")).toHaveCount(0);
  const chip = page.locator(".topbar, header").getByText("Low power", { exact: true });
  await expect(chip).toHaveCount(0);
  await page.getByLabel("Low power", { exact: true }).selectOption("low");
  await expect.poll(async () => (await raw("/v1/companion", "GET")).json.low_power).toBe(true);
  await expect(chip).toBeVisible();
  const announce = page.getByRole("checkbox", { name: /Tell me aloud/ });
  await announce.click();
  await expect.poll(async () => (await raw("/v1/companion", "GET")).json.preferences.announce).toBe(false);
  await expect(announce).not.toBeChecked();
  await page.locator("#companion-h").scrollIntoViewIfNeeded();
  await shot(page, "1080p-companion");
  await axe(page, "settings");
  await announce.click();
  await page.getByLabel("Low power", { exact: true }).selectOption("auto");
  await expect(chip).toHaveCount(0);
  // A notification that is not there cannot be opened, and that is said.
  expect((await raw("/v1/notices/999999999/reveal", "POST")).status).toBe(404);
});

test("voice mute from the UI blocks speech and listening at the API", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Settings" }).click();
  await expect(page.getByText(/large-v3-turbo \(local/)).toBeVisible({ timeout: 10_000 });
  const muteBox = page.getByRole("checkbox", { name: /Mute voice/ });
  await muteBox.click();
  await expect.poll(async () => (await raw("/v1/voice/status", "GET")).json.muted).toBe(true);
  await expect(muteBox).toBeChecked();
  expect((await raw("/v1/voice/speak", "POST", { text: "should not happen" })).status).toBe(409);
  expect((await raw("/v1/voice/listen/start", "POST")).status).toBe(409);
  await muteBox.click();
  await expect.poll(async () => (await raw("/v1/voice/status", "GET")).json.muted).toBe(false);
  await expect(muteBox).not.toBeChecked();
  await page.getByRole("button", { name: "Home" }).click();
  await page.getByRole("button", { name: "Mute voice" }).click();
  await expect.poll(async () => (await raw("/v1/voice/status", "GET")).json.muted).toBe(true);
  await page.getByRole("button", { name: "Unmute voice" }).click();
  await expect.poll(async () => (await raw("/v1/voice/status", "GET")).json.muted).toBe(false);
});
