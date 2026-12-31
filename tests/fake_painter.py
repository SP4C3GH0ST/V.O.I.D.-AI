"""A stand-in for the picture engine: the same few addresses, one plain colour. Started as a program by the tests."""

from __future__ import annotations

import base64
import io
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from PIL import Image

STEPS = 8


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
        self._say(202, {"id": "one"})


if __name__ == "__main__":
    given = dict(zip(sys.argv[1::2], sys.argv[2::2], strict=False))
    if "broken" in given["--vae"]:
        sys.exit("error: could not find the graphics card")
    Painter.key = Path(given["--api-key-file"]).read_text(encoding="utf-8")
    HTTPServer(("127.0.0.1", int(given["--listen-port"])), Painter).serve_forever()
