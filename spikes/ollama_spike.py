"""Phase 0 spike: verify Ollama tool calling, streaming, VRAM use and timeout handling.

Uses only the standard library and synthetic prompts. Writes a JSON report to
spikes/results/ollama_<model>.json. Run: uv run --python 3.12 spikes/ollama_spike.py qwen3:8b
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "http://127.0.0.1:11434"
NUM_CTX = 32768

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_project_status",
            "description": "Return the status of a VOID project by its identifier.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_id": {"type": "string", "description": "Project identifier"},
                    "include_tasks": {"type": "boolean"},
                },
                "required": ["project_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_numbers",
            "description": "Add two numbers and return the sum.",
            "parameters": {
                "type": "object",
                "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                "required": ["a", "b"],
            },
        },
    },
]


def post(path: str, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def gpu_used_mib() -> int | None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout
        return int(out.strip().splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


class VramSampler(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.peak: int | None = None
        self._halt = threading.Event()

    def run(self) -> None:
        while not self._halt.is_set():
            v = gpu_used_mib()
            if v is not None and (self.peak is None or v > self.peak):
                self.peak = v
            self._halt.wait(0.5)

    def stop(self) -> None:
        self._halt.set()
        self.join(timeout=5)


def chat(model: str, messages: list, tools: list | None = None, timeout: float = 300) -> dict:
    body = {"model": model, "messages": messages, "stream": False, "options": {"num_ctx": NUM_CTX}}
    if tools:
        body["tools"] = tools
    return post("/api/chat", body, timeout)


def test_tool_call_single(model: str) -> dict:
    t0 = time.perf_counter()
    r = chat(model, [{"role": "user", "content": "What is the status of project alpha-42? Include its tasks."}], TOOLS)
    calls = r.get("message", {}).get("tool_calls") or []
    ok = any(
        c["function"]["name"] == "get_project_status"
        and c["function"]["arguments"].get("project_id") == "alpha-42"
        for c in calls
    )
    return {"pass": ok, "latency_s": round(time.perf_counter() - t0, 2), "tool_calls": calls}


def test_tool_roundtrip(model: str) -> dict:
    t0 = time.perf_counter()
    msgs = [{"role": "user", "content": "Use the add_numbers tool to add 1234.5 and 8765.25, then tell me the result."}]
    r1 = chat(model, msgs, TOOLS)
    calls = r1.get("message", {}).get("tool_calls") or []
    if not calls or calls[0]["function"]["name"] != "add_numbers":
        return {"pass": False, "reason": "no add_numbers call", "raw": r1.get("message")}
    args = calls[0]["function"]["arguments"]
    result = float(args["a"]) + float(args["b"])
    msgs += [r1["message"], {"role": "tool", "tool_name": "add_numbers", "content": json.dumps({"sum": result})}]
    r2 = chat(model, msgs, TOOLS)
    text = r2.get("message", {}).get("content", "")
    ok = "9999.75" in text.replace(",", "")
    return {"pass": ok, "latency_s": round(time.perf_counter() - t0, 2), "args": args, "final_excerpt": text[-200:]}


def test_no_tool_needed(model: str) -> dict:
    r = chat(model, [{"role": "user", "content": "Reply with exactly the word: ready"}], TOOLS)
    calls = r.get("message", {}).get("tool_calls") or []
    return {"pass": not calls, "tool_calls": calls}


def test_streaming(model: str) -> dict:
    body = {
        "model": model, "stream": True, "options": {"num_ctx": NUM_CTX},
        "messages": [{"role": "user", "content": "Count from 1 to 20, separated by spaces. /no_think"}],
    }
    req = urllib.request.Request(BASE + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    first = None
    chunks = 0
    final: dict = {}
    with urllib.request.urlopen(req, timeout=300) as resp:
        for line in resp:
            if not line.strip():
                continue
            obj = json.loads(line)
            if obj.get("message", {}).get("content") and first is None:
                first = time.perf_counter() - t0
            chunks += 1
            if obj.get("done"):
                final = obj
    eval_count = final.get("eval_count") or 0
    eval_ns = final.get("eval_duration") or 0
    return {
        "pass": chunks > 1 and bool(final.get("done")),
        "chunks": chunks,
        "first_token_s": round(first, 2) if first else None,
        "tokens_per_s": round(eval_count / (eval_ns / 1e9), 1) if eval_ns else None,
    }


def test_timeout(model: str) -> dict:
    try:
        chat(model, [{"role": "user", "content": "Write a 3000 word essay on rivers."}], timeout=0.5)
        return {"pass": False, "reason": "request did not time out"}
    except (TimeoutError, socket.timeout):
        return {"pass": True, "error": "TimeoutError raised as expected"}
    except urllib.error.URLError as e:
        ok = isinstance(e.reason, (TimeoutError, socket.timeout))
        return {"pass": ok, "error": repr(e.reason)}


def test_unknown_model() -> dict:
    try:
        chat("void-nonexistent-model:0b", [{"role": "user", "content": "hi"}], timeout=30)
        return {"pass": False, "reason": "no error for unknown model"}
    except urllib.error.HTTPError as e:
        return {"pass": e.code == 404, "http_status": e.code}


def main() -> int:
    model = sys.argv[1] if len(sys.argv) > 1 else "qwen3:8b"
    post("/api/generate", {"model": model, "keep_alive": 0}, 60)
    time.sleep(2)
    baseline = gpu_used_mib()
    sampler = VramSampler()
    sampler.start()
    t0 = time.perf_counter()
    post("/api/generate", {"model": model, "prompt": "", "keep_alive": "10m", "options": {"num_ctx": NUM_CTX}}, 300)
    load_s = round(time.perf_counter() - t0, 2)

    results: dict = {}
    for name, fn in [
        ("tool_call_single", lambda: test_tool_call_single(model)),
        ("tool_roundtrip", lambda: test_tool_roundtrip(model)),
        ("no_tool_needed", lambda: test_no_tool_needed(model)),
        ("streaming", lambda: test_streaming(model)),
        ("timeout", lambda: test_timeout(model)),
        ("unknown_model", test_unknown_model),
    ]:
        try:
            results[name] = fn()
        except Exception as e:  # report every failure instead of aborting the run
            results[name] = {"pass": False, "exception": repr(e)}
        print(f"{name}: {'PASS' if results[name].get('pass') else 'FAIL'}", flush=True)

    sampler.stop()
    ps = json.loads(urllib.request.urlopen(BASE + "/api/ps", timeout=10).read())
    loaded = next((m for m in ps.get("models", []) if m.get("name") == model), {})
    report = {
        "model": model,
        "num_ctx": NUM_CTX,
        "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ollama_version": json.loads(urllib.request.urlopen(BASE + "/api/version", timeout=10).read())["version"],
        "load_seconds": load_s,
        "vram_baseline_mib": baseline,
        "vram_peak_mib": sampler.peak,
        "vram_model_delta_mib": (sampler.peak - baseline) if (sampler.peak and baseline is not None) else None,
        "ollama_reported_size_vram_bytes": loaded.get("size_vram"),
        "ollama_reported_size_bytes": loaded.get("size"),
        "results": results,
    }
    out = Path(__file__).parent / "results" / f"ollama_{model.replace(':', '_')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))
    print(f"report: {out}")
    return 0 if all(r.get("pass") for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
