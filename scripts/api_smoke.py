"""End-to-end smoke check against a running VOID API: health, capabilities, one chat turn over WebSocket.

Usage: VOID_API_TOKEN=... python scripts/api_smoke.py [base_url]. Synthetic prompt only.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time

import httpx
import websockets

from void import aio


async def main(base: str) -> int:
    token = os.environ["VOID_API_TOKEN"]
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(base_url=base, headers=headers, trust_env=False, timeout=30) as http:
        deadline = time.monotonic() + 120
        while True:
            health = (await http.get("/v1/health")).json()
            if health["status"] == "ok":
                break
            if time.monotonic() > deadline:
                print("health never became ok:", health)
                return 1
            await asyncio.sleep(2)
        caps = (await http.get("/v1/capabilities")).json()
        print("health:", {c["name"]: c["status"] for c in health["components"]})
        print(
            "runtime:",
            caps["runtime"],
            "fixture:",
            caps["runtime_is_fixture"],
            "privacy:",
            caps["privacy_mode"],
        )
        conv = (await http.post("/v1/conversations")).json()["id"]
        ws_url = base.replace("http", "ws", 1) + "/v1/events"
        async with websockets.connect(f"{ws_url}?since=0", additional_headers=headers) as ws:
            while json.loads(await ws.recv())["type"] != "replay.complete":
                pass
            t0 = time.perf_counter()
            run = (
                await http.post(
                    f"/v1/conversations/{conv}/messages", json={"text": "Reply with exactly: VOID ONLINE"}
                )
            ).json()["run"]
            first_delta = None
            while True:
                e = json.loads(await asyncio.wait_for(ws.recv(), 300))["event"]
                if e["run_id"] != run["id"]:
                    continue
                if e["type"] == "model.stream.delta" and first_delta is None:
                    first_delta = time.perf_counter() - t0
                if e["type"] == "model.stream.completed":
                    print("reply:", e["payload"]["text"][-80:].strip())
                if e["type"] == "run.state.changed" and e["payload"]["status"] in (
                    "succeeded",
                    "failed",
                    "cancelled",
                ):
                    print("final status:", e["payload"]["status"], e["payload"].get("error", ""))
                    break
        print(
            f"first delta {first_delta and round(first_delta, 2)}s, total {round(time.perf_counter() - t0, 2)}s"
        )
        events = (await http.get("/v1/events", params={"conversation_id": conv})).json()
        print("persisted events:", [e["type"] for e in events])
        ok = e["payload"]["status"] == "succeeded"
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(aio.run(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765")))
