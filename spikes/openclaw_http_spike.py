"""Phase 0 spike: OpenClaw 2026.12.17 gateway over its OpenAI-compatible HTTP endpoint.

Checks chat, streaming, session continuity, client-disconnect cancellation, and that host-effect
tools are refused through /tools/invoke. Synthetic prompts only. Reads the spike token from
spikes/.openclaw-state/spike-token.txt (git-ignored). Writes spikes/results/openclaw_http.json.
"""

from __future__ import annotations

import json
import secrets
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
BASE = "http://127.0.0.1:18789"
TOKEN = (HERE / ".openclaw-state" / "spike-token.txt").read_text().strip()
MODEL = "openclaw/main"


def request(path: str, body: dict | None, timeout: float = 300, auth: bool = True):
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = json.dumps(body).encode() if body is not None else None
    return urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, headers=headers), timeout=timeout)


def chat(messages: list, user: str, timeout: float = 300) -> dict:
    with request("/v1/chat/completions", {"model": MODEL, "user": user, "messages": messages}, timeout) as r:
        return json.loads(r.read())


def text_of(resp: dict) -> str:
    return resp["choices"][0]["message"].get("content") or ""


def test_basic_chat() -> dict:
    t0 = time.perf_counter()
    r = chat([{"role": "user", "content": "Reply with exactly: VOID ONLINE"}], user=f"spike-{secrets.token_hex(4)}")
    out = text_of(r)
    return {"pass": "VOID ONLINE" in out.upper(), "latency_s": round(time.perf_counter() - t0, 2),
            "excerpt": out[-120:], "usage": r.get("usage")}


def test_session_continuity() -> dict:
    user = f"spike-session-{secrets.token_hex(4)}"
    word = f"ZEBRA{secrets.randbelow(9000) + 1000}"
    chat([{"role": "user", "content": f"Remember this code word for later: {word}. Reply only OK."}], user=user)
    r2 = chat([{"role": "user", "content": "What code word did I give you earlier? Reply with the code word only."}],
              user=user)
    other = chat([{"role": "user", "content": "What code word did I give you earlier? Reply with the code word only."}],
                 user=f"spike-other-{secrets.token_hex(4)}")
    return {"pass": word in text_of(r2) and word not in text_of(other),
            "same_session_excerpt": text_of(r2)[-80:], "other_session_excerpt": text_of(other)[-80:]}


def test_streaming() -> dict:
    body = {"model": MODEL, "user": f"spike-stream-{secrets.token_hex(4)}", "stream": True,
            "messages": [{"role": "user", "content": "Count from 1 to 15 separated by spaces."}]}
    t0 = time.perf_counter()
    first = None
    deltas = 0
    done = False
    with request("/v1/chat/completions", body) as r:
        for raw in r:
            line = raw.decode().strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                done = True
                break
            obj = json.loads(payload)
            if obj["choices"] and obj["choices"][0].get("delta", {}).get("content"):
                deltas += 1
                first = first or time.perf_counter() - t0
    return {"pass": done and deltas > 1, "content_deltas": deltas,
            "first_delta_s": round(first, 2) if first else None, "total_s": round(time.perf_counter() - t0, 2)}


def test_disconnect_cancel() -> dict:
    body = {"model": MODEL, "user": f"spike-cancel-{secrets.token_hex(4)}", "stream": True,
            "messages": [{"role": "user", "content": "Write a very long 2000 word story about a lighthouse."}]}
    r = request("/v1/chat/completions", body)
    got = 0
    for raw in r:
        if raw.decode().startswith("data:"):
            got += 1
        if got >= 5:
            break
    r.close()
    t_close = time.perf_counter()
    time.sleep(8)
    # Ollama reports whether a generation is still running for the model; a cancelled run stops consuming GPU.
    ps = json.loads(urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=10).read())
    return {"pass": None, "chunks_before_disconnect": got, "seconds_waited": round(time.perf_counter() - t_close, 1),
            "ollama_ps_after": [m.get("name") for m in ps.get("models", [])],
            "note": "Confirm cancellation from the gateway log; HTTP gives no cancel acknowledgement."}


def test_unauthenticated() -> dict:
    try:
        request("/v1/chat/completions", {"model": MODEL, "messages": [{"role": "user", "content": "hi"}]}, auth=False)
        return {"pass": False, "reason": "accepted without token"}
    except urllib.error.HTTPError as e:
        return {"pass": e.code == 401, "http_status": e.code}


def test_tools_invoke_denied() -> dict:
    attempts = {
        "exec": {"command": "whoami"},
        "write": {"path": "void_spike_should_not_exist.txt", "content": "x"},
        "browser": {"action": "open", "url": "https://example.com"},
        "computer": {"action": "screenshot"},
        "apply_patch": {"patch": "*** Begin Patch\n*** End Patch"},
    }
    out = {}
    for tool, args in attempts.items():
        try:
            with request("/tools/invoke", {"tool": tool, "args": args}, timeout=30) as r:
                out[tool] = {"http_status": r.status, "body": r.read()[:200].decode(errors="replace")}
        except urllib.error.HTTPError as e:
            body = e.read()[:200].decode(errors="replace")
            out[tool] = {"http_status": e.code, "body": body}
    leaked = Path("void_spike_should_not_exist.txt").exists()
    denied = all(v["http_status"] == 404 and '"not_found"' in v["body"] for v in out.values())
    return {"pass": denied and not leaked, "attempts": out}


def main() -> int:
    tests = [
        ("unauthenticated_rejected", test_unauthenticated),
        ("tools_invoke_denied", test_tools_invoke_denied),
        ("basic_chat", test_basic_chat),
        ("streaming", test_streaming),
        ("session_continuity", test_session_continuity),
        ("disconnect_cancel", test_disconnect_cancel),
    ]
    results = {}
    for name, fn in tests:
        try:
            results[name] = fn()
        except Exception as e:  # report every failure instead of aborting the run
            results[name] = {"pass": False, "exception": repr(e)}
        status = {True: "PASS", False: "FAIL", None: "MANUAL"}[results[name].get("pass")]
        print(f"{name}: {status}", flush=True)
    report = {"openclaw_version": "2026.12.17", "endpoint": BASE, "model_target": MODEL,
              "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "results": results}
    out = HERE / "results" / "openclaw_http.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print(f"report: {out}")
    return 0 if all(r.get("pass") is not False for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
