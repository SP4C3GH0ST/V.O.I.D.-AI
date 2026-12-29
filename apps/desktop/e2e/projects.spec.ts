import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// Phase 6 UI gate: create cited report project, activate, run, approve interrupt, verify artifact + effects.
test.describe.configure({ mode: "serial" });

const api = new TestApi(8786);
let main: Desktop;

test.beforeAll(async () => {
  await api.start();
  main = await launchDesktop(api);
  await setContentPixels(main.app, 1920, 1080);
});

test.afterAll(async () => {
  await main?.app.close();
  await api.stop();
});

test("owner creates, activates, runs, and approves a durable project from the Projects screen", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Tasks" }).click();
  await expect(page.getByRole("heading", { name: "Tasks" })).toBeVisible();

  await expect(page.getByRole("heading", { name: "New Task" })).toBeVisible();
  await page.getByLabel("Project topic").fill("solar policy");
  await page.getByRole("radio", { name: "Full report" }).click();
  await page.getByRole("button", { name: "Activate", exact: true }).click();
  await expect(page.getByText("Solar policy task").first()).toBeVisible();

  await page.getByRole("button", { name: "Run Solar policy task" }).click();

  // Wait for the approval interrupt
  const approveBtn = page.getByRole("button", { name: "Approve approve_publish" });
  await expect(approveBtn).toBeVisible({ timeout: 15_000 });
  await approveBtn.click();

  // Should complete with artifact and confirmed effects
  await expect(page.getByText(/Artifacts: projects\//)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/artifact:confirmed/)).toBeVisible();

  // A weekly schedule shows when it runs next, and can be turned off.
  await page.getByRole("button", { name: "Schedule weekly Solar policy task" }).click();
  const weekly = page.getByRole("checkbox", { name: /Every Monday at 09:00/ });
  await expect(weekly).toBeChecked();
  await shot(page, "projects-phase6");
  await weekly.click();
  await expect(weekly).not.toBeChecked();

  const result = await new AxeBuilder({ page })
    .setLegacyMode(true)
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  const blocking = result.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(blocking.map((v) => v.id), "accessibility violations on Projects").toEqual([]);
});
