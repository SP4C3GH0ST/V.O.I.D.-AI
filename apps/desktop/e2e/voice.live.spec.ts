import { expect, test } from "@playwright/test";
import { launchDesktop, shot, TestApi } from "./harness";

// Phase 3 gate: voice -> open an approved app -> write a file -> verify. Recorded speech stands in for the
// microphone; recognition, model, tools, Notepad and the spoken reply are real. Run with VOID_LIVE=1.
test.skip(process.env.VOID_LIVE !== "1", "live voice test; set VOID_LIVE=1");
test.setTimeout(5 * 60_000);

test("a spoken request is heard, done, verified and answered aloud, then V.O.I.D. listens again", async () => {
  const api = new TestApi(8778, "assistant", {
    module: "tests.voice_api",
    env: { VOID_TEST_SPEECH: "Create a text note with a shopping list: milk, eggs and bread.|Goodbye." },
  });
  await api.start();
  const { app, page } = await launchDesktop(api);
  try {
    await page.getByRole("button", { name: "Start voice conversation" }).click();
    const bar = page.getByTestId("talk-bar");
    await expect(bar).toHaveAttribute("data-phase", "listening");
    await shot(page, "voice-listening");
    await expect(bar).toHaveAttribute("data-phase", "working", { timeout: 40_000 });
    await expect(page.locator(".message.user")).toContainText(/shopping list/i);
    await expect(bar).toHaveAttribute("data-phase", "speaking", { timeout: 120_000 });
    const reply = page.locator(".message.assistant").last();
    await expect(reply.locator(".step.ok").first()).toContainText("opened");
    await expect(reply.locator(".file-card")).toContainText(".txt");
    await shot(page, "voice-speaking");
    await expect(bar).toHaveAttribute("data-phase", "listening", { timeout: 60_000 });
    // "Goodbye" ends the conversation and releases the microphone.
    await expect(bar).toHaveCount(0, { timeout: 30_000 });
    const r = await fetch(`${api.url}/v1/voice/status`, { headers: { Authorization: `Bearer ${api.token}` } });
    expect(((await r.json()) as { listening: boolean }).listening).toBe(false);
  } finally {
    await app.close();
    await api.stop();
  }
});
