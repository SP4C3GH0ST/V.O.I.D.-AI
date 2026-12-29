import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// Tasks page no longer hosts the specialists factory; research work is created as a task.
test.describe.configure({ mode: "serial" });

const api = new TestApi(8785);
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

test("Tasks page creates work without a specialists factory", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Tasks", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Tasks", level: 1 })).toBeVisible();
  await expect(page.getByRole("heading", { name: "New Task" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Specialists" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Create research trio" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Agent factory" })).toHaveCount(0);
  await expect(page.getByText("Run an agent")).toHaveCount(0);
  await shot(page, "tasks-no-specialists");

  const result = await new AxeBuilder({ page }).setLegacyMode(true).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  const blocking = result.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(blocking.flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.target.join(" ")} ${n.any[0]?.message ?? ""}`)), "accessibility violations on Tasks").toEqual([]);
});
