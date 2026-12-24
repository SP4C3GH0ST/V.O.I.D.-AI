import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// Phase 5 UI gate: propose the trio, approve the researcher, run it, and see the labelled result survive a reload.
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

test("owner approves a specialist and runs it from the Agents screen", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Agents" }).click();
  await expect(page.getByRole("heading", { name: "Agents" })).toBeVisible();

  await page.getByLabel("Trio topic").fill("solar policy");
  await page.getByRole("button", { name: "Create research trio" }).click();
  await expect(page.getByText("Solar policy Researcher")).toBeVisible();
  await expect(page.getByText("Solar policy Writer")).toBeVisible();
  await expect(page.getByText("Solar policy Reviewer")).toBeVisible();

  // Drafts cannot run: only the Activate button is offered for the researcher.
  await page.getByRole("button", { name: "Activate Solar policy Researcher" }).click();
  await expect(page.getByText("active").first()).toBeVisible();

  await page.getByLabel("Agent to run").selectOption({ label: "Solar policy Researcher v1" });
  await page.getByLabel("Agent task").fill("Research rooftop solar permits.");
  await page.getByRole("button", { name: "Run agent" }).click();

  await expect(page.getByText("succeeded").first()).toBeVisible();
  await page.getByText("Output").first().click();
  await expect(page.getByText(/\[FIXTURE\] echo: Research rooftop solar permits\./)).toBeVisible();
  await shot(page, "agents-phase5");

  const result = await new AxeBuilder({ page }).setLegacyMode(true).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  const blocking = result.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(blocking.map((v) => v.id), "accessibility violations on Agents").toEqual([]);

  // Approved specialists are retained: reload and the researcher is still active.
  await page.reload();
  await page.getByRole("button", { name: "Agents" }).click();
  await expect(page.getByText("Solar policy Researcher").first()).toBeVisible();
  await expect(page.getByText("active").first()).toBeVisible();
});
