"""Print full /tools/invoke responses so a denial can be told apart from an argument error."""

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

TOKEN = (Path(__file__).parent / ".openclaw-state" / "spike-token.txt").read_text().strip()
CASES = {
    "exec": {"command": "whoami"},
    "write": {"path": "void_spike_should_not_exist.txt", "content": "x"},
    "browser": {"action": "open", "url": "https://example.com"},
    "computer": {"action": "screenshot"},
    "apply_patch": {"patch": "*** Begin Patch\n*** End Patch"},
    "session_status": {},
}


def invoke(tool: str, args: dict) -> tuple[int, str]:
    req = urllib.request.Request(
        "http://127.0.0.1:18789/tools/invoke",
        data=json.dumps({"tool": tool, "args": args}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {TOKEN}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


for _ in range(60):
    status, body = invoke("session_status", {})
    if status != 503:
        break
    time.sleep(2)

for tool, args in CASES.items():
    status, body = invoke(tool, args)
    print(f"{tool}: {status} {body[:300]}")
print("leaked file:", Path("void_spike_should_not_exist.txt").exists())
