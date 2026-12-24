"""Download the Kokoro speech model (Apache-2.0, about 340 MB) and check it against pinned hashes."""

from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path

from void.settings import get_settings

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {
    "kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main() -> None:
    root = get_settings().tts_root
    root.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        target = root / name
        if not target.exists():
            print(f"downloading {name} ...")
            part = target.with_suffix(".part")
            urllib.request.urlretrieve(BASE + name, part)  # noqa: S310
            if digest(part) != expected:
                part.unlink()
                raise SystemExit(f"{name}: downloaded file does not match the pinned hash")
            os.replace(part, target)
        elif digest(target) != expected:
            raise SystemExit(f"{name}: file on disk does not match the pinned hash")
        print(f"{name}: ok")


if __name__ == "__main__":
    main()
