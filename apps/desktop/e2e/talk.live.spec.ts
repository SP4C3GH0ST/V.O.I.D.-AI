import { expect, test } from "@playwright/test";
import { launchDesktop, shot, TestApi } from "./harness";

// A voice conversation from the greeting to the goodbye. Speech and recognition are real, the answers come from the
// test fixture, so no language model is needed. Run with VOID_LIVE=1; add VOID_TEST_QUIET=1 for no sound in the room.
test.skip(process.env.VOID_LIVE !== "1", "live voice test; set VOID_LIVE=1");
test.setTimeout(5 * 60_000);

test("it greets, answers, takes 'that will be all' and keeps listening until goodbye", async () => {
  const api = new TestApi(8778, "fixture", {
    module: "tests.voice_api",
    env: { VOID_TEST_SPEECH: "Tell me something about lighthouses.|That will be all.|Goodbye." },
  });
  await api.start();
  const { app, page } = await launchDesktop(api);
  try {
    await page.getByRole("button", { name: "Start voice conversation" }).click();
    const panel = page.getByTestId("talk-panel");
    await expect(panel).toHaveAttribute("data-phase", "speaking", { timeout: 30_000 });
    await expect(panel).toContainText(/Good (morning|afternoon|evening)/);
    await shot(page, "voice-greeting");
    await expect(panel).toHaveAttribute("data-phase", "listening", { timeout: 40_000 });

    await expect(page.locator(".message.user").first()).toContainText(/lighthouse/i, { timeout: 60_000 });
    await expect(page.locator(".message.assistant").first()).toContainText(/echo: .*lighthouse/i, { timeout: 30_000 });

    // The end of the subject gets one short answer of its own, and the microphone stays open.
    await expect(page.locator(".message.user").nth(1)).toContainText(/that will be all/i, { timeout: 60_000 });
    const farewell = page.locator(".message.assistant").nth(1);
    await expect(farewell.locator(".message-meta")).toBeVisible({ timeout: 30_000 });
    await expect(farewell).not.toContainText("echo:");
    await expect(panel).toHaveAttribute("data-phase", "listening", { timeout: 30_000 });

    await expect(panel).toHaveCount(0, { timeout: 60_000 });
    await expect(page.locator(".message.user")).toHaveCount(2);
  } finally {
    await app.close();
    await api.stop();
  }
});
