import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// Phase 6 UI gate: create a cited report task, activate it, run it without a second question, verify its files.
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

test("owner creates, activates and runs a task from the Tasks screen, and it stops when it is done", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Tasks", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Tasks", level: 1 })).toBeVisible();

  await expect(page.getByRole("heading", { name: "New Task" })).toBeVisible();
  await page.getByLabel("Project topic").fill("solar policy");
  await page.getByRole("radio", { name: "Full report" }).click();
  const formats = page.getByRole("group", { name: "Save options" });
  for (const name of ["Artifact", "Word", "PDF", "PowerPoint", "Excel", "Text file"]) {
    await expect(formats.getByRole("button", { name })).toBeVisible();
  }
  await formats.getByRole("button", { name: "Text file" }).click();
  await shot(page, "new-task-full");
  await page.getByRole("button", { name: "Activate", exact: true }).click();
  await expect(page.getByText("Solar policy task").first()).toBeVisible();

  await page.getByRole("button", { name: "Run Solar policy task" }).click();

  // The owner pressed the button, so nothing asks again: the run goes through to the end and stays finished.
  const task = page.getByRole("region", { name: "Finished" }).getByRole("article", { name: "Solar policy task" });
  await expect(task).toContainText("Done", { timeout: 20_000 });
  await expect(page.getByRole("button", { name: /^Approve/ })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Live now" })).toHaveCount(0);
  await expect(task.getByRole("button", { name: "Run Solar policy task" })).toHaveText("Run again");
  await expect(task.getByText("2 files saved and checked")).toBeVisible();
  await task.getByRole("button", { name: /^Show Solar policy report .*\.html$/ }).click();
  const pane = page.getByRole("complementary", { name: "Artifact" });
  await expect(page.frameLocator(".artifact-stage iframe").getByRole("heading", { level: 1 })).toContainText(/solar policy/i);
  await shot(page, "report-page");
  await pane.getByRole("button", { name: "Close the artifact" }).click();
  await expect(pane).toHaveCount(0);

  // A weekly schedule shows when it runs next, and can be turned off.
  await page.getByRole("button", { name: "Schedule weekly Solar policy task" }).click();
  const weekly = page.getByRole("checkbox", { name: /Every Monday at 09:00/ });
  await expect(weekly).toBeChecked();
  await expect(page.getByRole("region", { name: "Planned" })).toContainText("Next: Monday");
  await shot(page, "projects-phase6");
  await weekly.click();
  await expect(weekly).not.toBeChecked();
  for (const [w, h] of [[1366, 728], [1100, 640]] as const) {
    await setContentPixels(main.app, w, h);
    await page.waitForTimeout(400);
    await shot(page, `tasks-${w}`);
  }

  const result = await new AxeBuilder({ page })
    .setLegacyMode(true)
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  const blocking = result.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(blocking.flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.target.join(" ")} ${n.any[0]?.message ?? ""}`)), "accessibility violations on Projects").toEqual([]);
});
