"""A stand-in for the picture engine: the same few addresses, plain colours. Started as a program by the tests."""

from __future__ import annotations

import base64
import io
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import av
import numpy as np
from PIL import Image

STEPS = 8


def film(order: dict[str, Any]) -> bytes:
    """A short clip that gets brighter, with a quiet tone, as the engine packs it."""
    held = io.BytesIO()
    with av.open(held, "w", format="webm") as target:
        shown = target.add_stream("libvpx", rate=order["fps"])
        shown.width, shown.height, shown.pix_fmt = order["width"], order["height"], "yuv420p"
        heard = target.add_stream("libopus", rate=48_000)
        for i in range(order["video_frames"]):
            picture = np.full((order["height"], order["width"], 3), min(255, i * 4), np.uint8)
            target.mux(shown.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")))
        target.mux(shown.encode(None))
        count = 48_000 * order["video_frames"] // order["fps"]
        tone = (np.sin(np.arange(count) / 20) * 3_000).astype(np.int16)
        sound = av.AudioFrame.from_ndarray(np.repeat(tone, 2)[None], format="s16", layout="stereo")
        sound.sample_rate = 48_000
        target.mux(heard.encode(sound))
        target.mux(heard.encode(None))
    return held.getvalue()


class Painter(BaseHTTPRequestHandler):
    key = ""
    order: dict[str, Any] = {}  # noqa: RUF012 - one order at a time
    asked = 0

    def log_message(self, format: str, *args: object) -> None:
        return

    def _say(self, code: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _state(self) -> dict[str, Any]:
        order = Painter.order
        if order["prompt"].startswith("fail"):
            return {"status": "failed", "error": {"message": "out of memory"}}
        Painter.asked += 1
        if Painter.asked <= STEPS:
            progress = {"stage": "sampling", "completed": Painter.asked, "total": STEPS, "unit": "steps"}
            return {"status": "generating", "progress": progress}
        if "video_frames" in order:
            return {"status": "completed", "result": {"b64_json": base64.b64encode(film(order)).decode()}}
        held = io.BytesIO()
        Image.new("RGB", (order["width"], order["height"]), (32, 144, 96)).save(held, "PNG")
        return {
            "status": "completed",
            "result": {"images": [{"b64_json": base64.b64encode(held.getvalue()).decode()}]},
        }

    def do_GET(self) -> None:
        if self.headers.get("Authorization") != f"Bearer {Painter.key}":
            self._say(401, {})
        else:
            self._say(200, {} if self.path == "/sdcpp/v1/capabilities" else self._state())

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != f"Bearer {Painter.key}":
            self._say(401, {})
            return
        Painter.order = body
        Painter.asked = 0
        # What was ordered, for the tests to read.
        Path("order.json").write_text(json.dumps({"path": self.path, **body}), encoding="utf-8")
        self._say(202, {"id": "one"})


if __name__ == "__main__":
    given = dict(zip(sys.argv[1::2], sys.argv[2::2], strict=False))
    Path("command.json").write_text(json.dumps(sys.argv[1:]), encoding="utf-8")
    if "broken" in given["--vae"]:
        sys.exit("error: could not find the graphics card")
    Painter.key = Path(given["--api-key-file"]).read_text(encoding="utf-8")
    HTTPServer(("127.0.0.1", int(given["--listen-port"])), Painter).serve_forever()
