import { expect, test } from "@playwright/test";
import { launchDesktop, openSteps, shot, TestApi } from "./harness";

// Phase 3 gate: voice -> open an approved app -> write a file -> verify. Recorded speech stands in for the
// microphone; recognition, model, tools, Notepad and the spoken reply are real. Run with VOID_LIVE=1.
test.skip(process.env.VOID_LIVE !== "1", "live voice test; set VOID_LIVE=1");
test.setTimeout(10 * 60_000);

test("the owner talks over a reply, which stops, and the conversation goes on in the same chat", async () => {
  const api = new TestApi(8778, "assistant", {
    module: "tests.voice_api",
    env: {
      VOID_TEST_SPEECH: "Tell me a long story about a lighthouse keeper.|!No, actually, tell me in one sentence what volcanoes are.|Goodbye.",
      VOID_TEST_KNOWS_OWNER: "1",
    },
  });
  await api.start();
  await api.warmed();
  const { app, page } = await launchDesktop(api);
  try {
    await page.getByRole("button", { name: "Start voice conversation" }).click();
    const panel = page.getByTestId("talk-panel");
    await expect(page.getByTestId("core-stage")).toHaveAttribute("data-display", "face");
    // The greeting comes first.
    await expect(panel).toHaveAttribute("data-phase", "listening", { timeout: 60_000 });
    await expect(page.locator(".message.user").first()).toContainText(/lighthouse/i, { timeout: 60_000 });
    await expect(panel).toHaveAttribute("data-phase", "speaking", { timeout: 60_000 });
    await expect(panel).toHaveAttribute("data-phase", "listening", { timeout: 30_000 });
    await expect(page.locator(".message.user").nth(1)).toContainText(/volcano/i, { timeout: 30_000 });
    await expect(panel).toHaveAttribute("data-phase", "speaking", { timeout: 60_000 });
    await page.waitForTimeout(1500);
    await shot(page, "voice-conversation");
    await expect(panel).toHaveCount(0, { timeout: 120_000 });
    await expect(page.locator(".message.user")).toHaveCount(2);
    await expect(page.locator(".message.assistant").last()).toContainText(/volcano|lava|magma|erupt/i);
    await expect(page.locator(".conversation-row")).toHaveCount(1);
  } finally {
    await app.close();
    await api.stop();
  }
});

test("a spoken request is heard, done, verified and answered aloud, then V.O.I.D. listens again", async () => {
  const api = new TestApi(8778, "assistant", {
    module: "tests.voice_api",
    env: { VOID_TEST_SPEECH: "Create a text note with a shopping list: milk, eggs and bread.|Goodbye." },
  });
  await api.start();
  await api.warmed();
  const { app, page } = await launchDesktop(api);
  try {
    await page.getByRole("button", { name: "Start voice conversation" }).click();
    const bar = page.getByTestId("talk-panel");
    await expect(bar).toHaveAttribute("data-phase", "listening", { timeout: 60_000 });
    await shot(page, "voice-listening");
    await expect(bar).toHaveAttribute("data-phase", "working", { timeout: 40_000 });
    await expect(page.locator(".message.user")).toContainText(/shopping list/i);
    await expect(bar).toHaveAttribute("data-phase", "speaking", { timeout: 120_000 });
    const reply = page.locator(".message.assistant").last();
    await openSteps(reply);
    await expect(reply.locator(".step.ok").first()).toContainText("opened");
    await expect(reply.locator(".file-chip")).toContainText(".txt");
    await shot(page, "voice-speaking");
    await expect(bar).toHaveAttribute("data-phase", "listening", { timeout: 60_000 });
    // "Goodbye" ends the conversation and releases the microphone.
    await expect(bar).toHaveCount(0, { timeout: 30_000 });
    // Its own voice came back through the microphone all along, and none of it was taken for the owner.
    await expect(page.locator(".message.user")).toHaveCount(1);
    const r = await fetch(`${api.url}/v1/voice/status`, { headers: { Authorization: `Bearer ${api.token}` } });
    expect(((await r.json()) as { listening: boolean }).listening).toBe(false);
  } finally {
    await app.close();
    await api.stop();
  }
});

test("a story asked for aloud is told as a story, from looked-up facts, and V.O.I.D. never answers itself", async () => {
  const api = new TestApi(8778, "assistant", {
    module: "tests.voice_api",
    env: { VOID_TEST_SPEECH: "Tell me the story of Avengers Infinity War and Endgame, not a list of films.|Thank you.|Goodbye." },
  });
  await api.start();
  await api.warmed();
  const { app, page } = await launchDesktop(api);
  try {
    await page.getByRole("button", { name: "Start voice conversation" }).click();
    const panel = page.getByTestId("talk-panel");
    await expect(panel).toHaveAttribute("data-phase", "speaking", { timeout: 60_000 });
    const story = page.locator(".message.assistant").first();
    await openSteps(story);
    await expect(story.locator(".step.ok").first()).toContainText("Wikipedia", { timeout: 60_000 });
    await expect(story).toContainText("Tony", { timeout: 60_000 });
    await shot(page, "voice-story");
    // A long story takes minutes to say. The next words come only when it is over.
    await expect(panel).toHaveCount(0, { timeout: 8 * 60_000 });
    // A plain "Thank you." needs no answer: V.O.I.D. stays quiet and listens on, until "Goodbye."
    await expect(page.locator(".message.user")).toHaveCount(1);
    expect((await story.innerText()).split(/\s+/).length).toBeGreaterThan(300);
    // Nobody talked during the story, so it was told to its end.
    expect(api.log()).not.toContain("interrupted:");
  } finally {
    await app.close();
    await api.stop();
  }
});
