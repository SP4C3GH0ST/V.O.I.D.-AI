"""Find and store model folders on this PC. Product defaults stay generic."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

KINDS = ("ollama", "whisper", "kokoro", "speaker", "image", "video")

_MARKERS = {
    "whisper": ("model.bin", "config.json", "tokenizer.json"),
    "kokoro": ("kokoro-v1.0.onnx", "voices-v1.0.bin"),
    "speaker": ("speaker.onnx", "embedding.onnx", "model.onnx"),
    "ollama": ("blobs", "manifests"),
    "image": (
        "diffusion_models",
        "text_encoders",
        "model.safetensors",
        "diffusion_pytorch_model.safetensors",
    ),
    "video": ("diffusion_models", "text_encoders"),
}


def _data_dir() -> Path:
    override = os.environ.get("VOID_PERSONAL_DIR")
    if override:
        return Path(override).parent if Path(override).name == "personal" else Path(override)
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "VOID"


def models_path() -> Path:
    override = os.environ.get("VOID_PERSONAL_DIR")
    folder = Path(override) if override else _data_dir() / "personal"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "models.json"


def _looks_like(kind: str, folder: Path) -> bool:
    if not folder.is_dir():
        return False
    markers = _MARKERS.get(kind, ())
    if kind == "whisper":
        return any((folder / name).exists() for name in ("large-v3-turbo", "small.en", "base")) or any(
            folder.glob("**/model.bin")
        )
    if kind in ("image", "video"):
        return any((folder / name).exists() for name in markers)
    return any((folder / name).exists() for name in markers) or any(folder.iterdir())


def candidates() -> list[Path]:
    home = Path.home()
    found: list[Path] = []
    env = os.environ.get("OLLAMA_MODELS")
    extras = [
        Path(env) if env else None,
        _data_dir() / "models",
        home / ".ollama" / "models",
    ]
    for item in extras:
        if item and item.exists() and item not in found:
            found.append(item)
    # Which drives are looked through. The tests name none, so that they see the same on every PC.
    for drive in os.environ.get("VOID_MODEL_DRIVES", "CDEFG"):
        root = Path(f"{drive}:/ollama-models")
        if root.exists() and root not in found:
            found.append(root)
    return found


def discover() -> dict[str, str]:
    """Guess folders from this PC. Empty string means VOID should ask."""
    roots = candidates()
    out = {kind: "" for kind in KINDS}
    ollama = next((str(p) for p in roots if _looks_like("ollama", p) or (p / "whisper").exists()), "")
    if not ollama and roots:
        ollama = str(roots[0])
    out["ollama"] = ollama
    base = Path(ollama) if ollama else None
    for kind in ("whisper", "kokoro", "speaker", "image", "video"):
        options = []
        if base:
            options.extend([base / kind, base])
        options.append(_data_dir() / "models" / kind)
        for option in options:
            if _looks_like(kind, option):
                out[kind] = str(option)
                break
    return out


def load_models() -> dict[str, str]:
    path = models_path()
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = raw
        except (OSError, json.JSONDecodeError):
            data = {}
    guessed = discover()
    out = {}
    for kind in KINDS:
        value = str(data.get(kind) or guessed.get(kind) or "").strip()
        out[kind] = value
    return out


def save_models(patch: dict[str, str]) -> dict[str, str]:
    current = load_models()
    for kind, value in patch.items():
        if kind not in KINDS:
            continue
        text = str(value or "").strip()
        if text:
            folder = Path(text)
            if not folder.exists():
                raise ValueError(f"{kind} folder was not found: {text}")
            current[kind] = str(folder)
        else:
            current[kind] = ""
    models_path().write_text(json.dumps(current, indent=2), encoding="utf-8")
    return current


def _places_path() -> Path:
    return models_path().with_name("places.json")


def more_places() -> list[Path]:
    """Folders the owner added, in which picture and video models are looked for as well."""
    try:
        raw = json.loads(_places_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [Path(p) for p in raw if isinstance(p, str)] if isinstance(raw, list) else []


def remember_place(folder: Path) -> None:
    now = [str(p) for p in more_places()]
    if str(folder) not in now:
        _places_path().write_text(json.dumps([*now, str(folder)], indent=2), encoding="utf-8")


def forget_place(folder: Path) -> None:
    now = [str(p) for p in more_places() if p != folder]
    _places_path().write_text(json.dumps(now, indent=2), encoding="utf-8")


def folder_for(kind: str) -> Path | None:
    value = load_models().get(kind) or ""
    return Path(value) if value else None


VOICE, PICTURES = ("whisper", "kokoro", "speaker"), ("image", "video")


def settle_in(*, voice: Path | None = None, pictures: Path | None = None) -> dict[str, str]:
    """Gives every kind of model that has no place yet one in the folder chosen for it. What is here already stays.

    Ollama looks after its own models: it is told about its folder by OLLAMA_MODELS, before it starts.
    """
    known = load_models()
    chosen = {kind: voice for kind in VOICE} | {kind: pictures for kind in PICTURES}
    fresh = {
        kind: folder / kind
        for kind, folder in chosen.items()
        if folder is not None and not (known.get(kind) and Path(known[kind]).is_dir())
    }
    for place in fresh.values():
        place.mkdir(parents=True, exist_ok=True)
    return save_models({kind: str(place) for kind, place in fresh.items()})


def status() -> dict[str, Any]:
    stored = load_models()
    rows = []
    for kind in KINDS:
        path = stored.get(kind) or ""
        folder = Path(path) if path else None
        rows.append(
            {
                "kind": kind,
                "path": path,
                "exists": bool(folder and folder.exists()),
                "hint": _hint(kind),
            }
        )
    return {
        "instruction": (
            "Point each model type at the folder that holds its files. "
            "Ollama is the chat-model store. Whisper is speech recognition. "
            "Kokoro is speech output. Speaker is the voiceprint. "
            "Image is the model that paints pictures, and video the one that films. "
            "Use Browse to pick a folder from File Explorer, or Search to look on this PC."
        ),
        "folders": rows,
        "candidates": [str(p) for p in candidates()],
    }


def _hint(kind: str) -> str:
    return {
        "ollama": "The folder Ollama uses for language models, often named ollama-models.",
        "whisper": "The folder that contains the Whisper speech model directories.",
        "kokoro": "The folder that contains kokoro-v1.0.onnx and voices-v1.0.bin.",
        "speaker": "The folder that contains the speaker voiceprint model.",
        "image": "The folder that contains the picture model, with diffusion_models, text_encoders and vae in it.",
        "video": "The folder that contains the video model, with diffusion_models, text_encoders and vae in it.",
    }.get(kind, "Choose the folder that holds these model files.")


if __name__ == "__main__":
    # `python -m void.personal.models --voice <folder> --pictures <folder>`, for the installer.
    parser = argparse.ArgumentParser()
    parser.add_argument("--voice", type=Path)
    parser.add_argument("--pictures", type=Path)
    for found_kind, found_place in settle_in(**vars(parser.parse_args())).items():
        print(f"{found_kind}: {found_place or '-'}")
