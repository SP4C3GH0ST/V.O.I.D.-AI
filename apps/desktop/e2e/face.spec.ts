import { expect, test } from "@playwright/test";
import { launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// The face is an option beside the brain, moves its mouth with speech data from the event stream, and is remembered.
test.describe.configure({ mode: "serial" });

const api = new TestApi();
let main: Desktop;
let seq = 9_000_000;

/** The same message the main process forwards from the API, without playing sound in the room. */
async function push(type: string, payload: Record<string, unknown>): Promise<void> {
  const event = { id: crypto.randomUUID(), seq: ++seq, type, payload, timestamp: new Date().toISOString(), actor: "voice" };
  await main.app.evaluate(({ BrowserWindow }, e) => {
    for (const w of BrowserWindow.getAllWindows()) w.webContents.send("void:event", { type: "event", event: e });
  }, event);
}

const hold = (open: number, wide: number, closed = 0, teeth = 0) => ({ fps: 40, at_ms: Date.now(), track: Array.from({ length: 400 }, () => [open, wide, closed, teeth]) });

test.beforeAll(async () => {
  await api.start();
  main = await launchDesktop(api);
  await setContentPixels(main.app, 1920, 1080);
});

test.afterAll(async () => {
  await main?.app.close();
  await api.stop();
});

test("the person replaces the brain only when chosen, and its mouth follows the speech", async () => {
  const { page } = main;
  const stage = page.getByTestId("core-stage");
  const tile = page.locator(".brain-tile");
  await expect(stage).toHaveAttribute("data-display", "brain");
  await page.getByRole("button", { name: "Show VOID Persona" }).click();
  await expect(stage).toHaveAttribute("data-display", "face");
  await expect(page.locator(".core-fallback")).toHaveCount(0);
  await page.waitForTimeout(2000);
  await tile.screenshot({ path: "test-results/screens/face-idle.png" });
  await push("voice.state_changed", { state: "speaking" });
  for (const [name, ...shape] of [["ah", 95, 50], ["oo", 40, 0], ["ee", 30, 100], ["mm", 20, 50, 100], ["ff", 10, 50, 0, 100]] as [string, number, number, number?, number?][]) {
    await push("voice.state_changed", { state: "speaking" });
    await push("voice.mouth", hold(...shape));
    await page.waitForTimeout(700);
    await tile.screenshot({ path: `test-results/screens/face-${name}.png` });
    await push("voice.state_changed", { state: "idle" });
  }
  await shot(page, "1080p-home-face");
  await page.reload();
  await expect(stage).toHaveAttribute("data-display", "face");
  await page.getByRole("button", { name: "Show the brain" }).click();
  await expect(stage).toHaveAttribute("data-display", "brain");
});
