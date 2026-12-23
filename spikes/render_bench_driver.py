"""Phase 0 spike: measure the render bench frame times with and without local inference load.

Launches a separate Microsoft Edge window (throwaway profile, background throttling disabled) on the
render bench served at http://127.0.0.1:5179, drives it over the DevTools protocol, and writes
spikes/results/render_bench.json.
Run: uv run --python 3.12 --no-project --with websockets==15.0.1 spikes/render_bench_driver.py
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import websockets

HERE = Path(__file__).parent
PORT = 9333
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
SECONDS = 15


def gpu_sample() -> tuple[int, int]:
    out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True, check=True).stdout
    util, mem = (int(x) for x in out.strip().split(","))
    return util, mem


def run_inference(stop: threading.Event) -> None:
    body = json.dumps({"model": "qwen3:8b", "stream": False, "options": {"num_ctx": 32768, "num_predict": 4000},
                       "messages": [{"role": "user", "content": "Write a 3000 word essay about the history of maps."}]})
    while not stop.is_set():
        req = urllib.request.Request("http://127.0.0.1:11434/api/chat", data=body.encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=600).read()


class Cdp:
    """Opens a short-lived DevTools connection per call so long recording waits cannot drop it."""

    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url

    async def evaluate(self, expression: str):
        async with websockets.connect(self.ws_url, max_size=None, ping_interval=None) as ws:
            await ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                                      "params": {"expression": expression, "returnByValue": True,
                                                 "awaitPromise": True}}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("id") == 1:
                    return msg["result"]["result"].get("value")


async def record(cdp: Cdp, label: str, under_load: bool) -> dict:
    stop = threading.Event()
    worker = None
    if under_load:
        worker = threading.Thread(target=run_inference, args=(stop,), daemon=True)
        worker.start()
        for _ in range(60):
            if gpu_sample()[0] >= 80:
                break
            await asyncio.sleep(0.5)
    samples = []
    await cdp.evaluate(f"window.voidBench.start({json.dumps(label)}, {SECONDS})")
    end = time.time() + SECONDS + 1
    while time.time() < end:
        samples.append(await asyncio.to_thread(gpu_sample))
        await asyncio.sleep(1)
    result = json.loads(await cdp.evaluate(f"JSON.stringify(window.voidBench.results[{json.dumps(label)}] || null)"))
    stop.set()
    return {"frames": result, "gpu_util_pct_mean": round(sum(s[0] for s in samples) / len(samples), 1),
            "gpu_mem_mib_max": max(s[1] for s in samples), "under_inference_load": under_load}


async def bench(url_query: str, profile: Path) -> dict:
    proc = subprocess.Popen([
        str(EDGE), f"--remote-debugging-port={PORT}", f"--user-data-dir={profile}", "--no-first-run",
        "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
        "--disable-backgrounding-occluded-windows", "--window-size=1600,900", "--new-window",
        f"http://127.0.0.1:5179/{url_query}",
    ])
    try:
        for _ in range(40):
            try:
                targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=2).read())
                page = next(t for t in targets if t["type"] == "page" and "5179" in t["url"])
                break
            except Exception:
                await asyncio.sleep(0.5)
        else:
            raise RuntimeError("Edge DevTools target not found")
        cdp = Cdp(page["webSocketDebuggerUrl"])
        for _ in range(40):
            if await cdp.evaluate("typeof window.voidBench?.start === 'function'"):
                break
            await asyncio.sleep(0.5)
        await asyncio.sleep(3)
        gpu = await cdp.evaluate("window.voidBench.gpu")
        idle = await record(cdp, "idle", under_load=False)
        loaded = await record(cdp, "inference", under_load=True)
        return {"query": url_query, "renderer": gpu, "idle": idle, "inference": loaded}
    finally:
        proc.terminate()
        await asyncio.sleep(2)


async def main() -> None:
    profile = Path(tempfile.mkdtemp(prefix="void-render-bench-"))
    try:
        runs = [await bench("?particles=60000", profile), await bench("?particles=60000&fps=30", profile)]
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    report = {"date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "browser": "Microsoft Edge",
              "seconds_per_window": SECONDS, "runs": runs}
    out = HERE / "results" / "render_bench.json"
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
