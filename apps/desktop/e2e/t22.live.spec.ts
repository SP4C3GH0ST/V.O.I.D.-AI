import { expect, test, type Page } from "@playwright/test";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { APP_DIR, launchDesktop, TestApi, type Desktop } from "./harness";

// T22 (preliminary): VRAM, frame time and response latency while qwen3 generates and the 3D core renders.
// Live only: needs Ollama with qwen3:8b and a free OpenClaw port. Run with VOID_LIVE=1.
test.skip(process.env.VOID_LIVE !== "1", "live performance test; set VOID_LIVE=1");
test.describe.configure({ mode: "serial" });
test.setTimeout(15 * 60_000);

const PROMPT =
  "Write a vivid short story of about 1200 words about a lighthouse keeper during a storm. Plain prose, no headings.";
const DESKTOP_LOG = path.join(process.env.LOCALAPPDATA ?? os.homedir(), "VOID", "logs", "desktop.log");
const RESULTS = path.join(APP_DIR, "test-results", "t22.json");

interface GpuSample {
  t: number;
  usedMiB: number;
  totalMiB: number;
  util: number;
}

function sampleGpu(): { stop: () => GpuSample[] } {
  const samples: GpuSample[] = [];
  const p = spawn("nvidia-smi", ["--query-gpu=memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits", "-lms", "500"], {
    windowsHide: true,
  });
  let buf = "";
  p.stdout.on("data", (d: Buffer) => {
    buf += d.toString();
    const lines = buf.split(/\r?\n/);
    buf = lines.pop() ?? "";
    for (const line of lines) {
      const [used, total, util] = line.split(",").map((s) => Number(s.trim()));
      if (used !== undefined && total !== undefined && util !== undefined && !Number.isNaN(used)) {
        samples.push({ t: Date.now(), usedMiB: used, totalMiB: total, util });
      }
    }
  });
  return {
    stop: () => {
      p.kill();
      return samples;
    },
  };
}

interface FrameLine {
  at: number;
  status: string;
  fps: number;
  p95: number;
  particles: number;
  quality: number;
}

/** Frame reports from this harness's app only; other V.O.I.D. windows log to the same file. */
function frameLines(since: number, pid: number): FrameLine[] {
  if (!fs.existsSync(DESKTOP_LOG)) return [];
  const out: FrameLine[] = [];
  for (const line of fs.readFileSync(DESKTOP_LOG, "utf8").split(/\r?\n/)) {
    const m = /^(\S+) \[(\d+)\] frames view=main status=(\w+) fps=([\d.]+) p50=[\d.]+ms p95=([\d.]+)ms particles=(\d+) quality=([\d.]+)/.exec(line);
    if (!m || Number(m[2]) !== pid) continue;
    const at = Date.parse(m[1] ?? "");
    if (at < since) continue;
    out.push({ at, status: m[3] ?? "", fps: Number(m[4]), p95: Number(m[5]), particles: Number(m[6]), quality: Number(m[7]) });
  }
  return out;
}

interface Appearance {
  enable3d: boolean;
  fps: "30" | "60";
  lowPower: boolean;
}

async function configure(page: Page, a: Appearance): Promise<void> {
  await page.getByRole("button", { name: /^Settings/ }).click();
  await page.getByLabel("3D display").setChecked(a.enable3d);
  await page.locator("#motion").selectOption("full");
  await page.locator("#fps").selectOption(a.fps);
  await page.getByLabel("Low-power brain while the model is working").setChecked(a.lowPower);
  await page.getByRole("button", { name: /^Home/ }).click();
}

/** Sends PROMPT in a new conversation; returns time to first visible token and to completion (ms). */
async function timedRun(page: Page): Promise<{ firstTokenMs: number; totalMs: number; chars: number }> {
  await page.getByRole("button", { name: "New conversation" }).click();
  await expect(page.locator(".message")).toHaveCount(0);
  // Quick mode: these timings compare rendering load, so time spent reasoning would only add noise.
  await page.getByText("Quick", { exact: true }).click();
  await page.locator("#composer").fill(PROMPT);
  const t0 = Date.now();
  await page.locator("#composer").press("Enter");
  await page.waitForFunction(
    () => {
      const bubbles = document.querySelectorAll(".message.assistant .bubble");
      const last = bubbles[bubbles.length - 1];
      return !!last && !last.querySelector(".typing") && (last.textContent ?? "").trim().length > 0;
    },
    undefined,
    { timeout: 180_000, polling: 50 },
  );
  const firstTokenMs = Date.now() - t0;
  await expect(page.getByTestId("core-stage")).toHaveAttribute("data-status", /executing|planning/, { timeout: 5_000 }).catch(() => undefined);
  await expect(page.getByTestId("core-stage")).toHaveAttribute("data-status", "idle", { timeout: 300_000 });
  const totalMs = Date.now() - t0;
  const chars = await page.evaluate(() => {
    const bubbles = document.querySelectorAll(".message.assistant .bubble");
    return (bubbles[bubbles.length - 1]?.textContent ?? "").length;
  });
  const failed = await page.locator(".message.assistant .run-status").last().textContent().catch(() => null);
  expect(failed ?? "", "run did not succeed").not.toMatch(/failed|cancelled/);
  return { firstTokenMs, totalMs, chars };
}

const api = new TestApi(8776, "openclaw");
let desktop: Desktop;
let mainPid = -1;
const results: Record<string, unknown> = {};

test.beforeAll(async () => {
  const idle = sampleGpu();
  await new Promise((r) => setTimeout(r, 3000));
  const before = idle.stop();
  results.vramBeforeApiMiB = Math.max(...before.map((s) => s.usedMiB));
  results.vramTotalMiB = before[0]?.totalMiB;
  await api.start();
  desktop = await launchDesktop(api);
  await desktop.app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.setContentSize(1920, 1080));
  mainPid = await desktop.app.evaluate(() => process.pid);
});

test.afterAll(async () => {
  // The windows are visible; if anything else used them, the measurement is not trustworthy.
  const r = await fetch(`${api.url}/v1/events?limit=1000`, { headers: { Authorization: `Bearer ${api.token}` } });
  const events = (await r.json()) as { type: string; conversation_id: string | null }[];
  const submits = events.filter((e) => e.type === "conversation.user_submitted");
  results.submissions = submits.length;
  results.distinctConversations = new Set(submits.map((e) => e.conversation_id)).size;
  results.clean = submits.length === 1 + SCENARIOS.length && results.distinctConversations === submits.length;
  fs.mkdirSync(path.dirname(RESULTS), { recursive: true });
  fs.writeFileSync(RESULTS, JSON.stringify(results, null, 2));
  console.log(JSON.stringify(results, null, 2));
  await desktop?.app.close();
  await api.stop();
});

test("warm-up: load the model once so later timings exclude the cold start", async () => {
  await configure(desktop.page, { enable3d: false, fps: "60", lowPower: true });
  results.warmup = await timedRun(desktop.page);
});

const SCENARIOS: { name: string; a: Appearance }[] = [
  { name: "core-off", a: { enable3d: false, fps: "60", lowPower: true } },
  { name: "core-full-60fps", a: { enable3d: true, fps: "60", lowPower: false } },
  { name: "core-low-power-default", a: { enable3d: true, fps: "30", lowPower: true } },
];

for (const s of SCENARIOS) {
  test(`scenario ${s.name}`, async () => {
    const { page } = desktop;
    await configure(page, s.a);
    await page.waitForTimeout(3000);
    const gpu = sampleGpu();
    const since = Date.now();
    // OpenClaw's repetition guard occasionally ends a long story early; that is model behaviour, so retry once.
    const timing = await timedRun(page).catch(async (e: Error) => {
      results[`${s.name}-first-attempt-error`] = e.message.split("\n").find((l) => l.includes("Received")) ?? e.message;
      return timedRun(page);
    });
    // Let the frame window that covers the end of the run flush to the log.
    await page.waitForTimeout(11_000);
    const samples = gpu.stop();
    const frames = frameLines(since, mainPid);
    const busy = frames.filter((f) => f.status === "executing" || f.status === "planning");
    results[s.name] = {
      ...timing,
      charsPerSecond: Math.round((timing.chars / Math.max(1, timing.totalMs - timing.firstTokenMs)) * 1000),
      vramPeakMiB: Math.max(...samples.map((x) => x.usedMiB)),
      gpuUtilPeak: Math.max(...samples.map((x) => x.util)),
      framesDuringRun: busy,
      framesAll: frames,
    };
  });
}
