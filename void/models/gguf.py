"""What a GGUF file says about itself, read from its first few megabytes. The weights are never touched."""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import IO, Any

_PLAIN = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
_TEXT, _LIST = 8, 9
_MOST_KEYS, _MOST_TEXT, _MOST_ITEMS = 4_096, 4 * 1024 * 1024, 4_000_000
_KEPT = 64
"""Longer lists, such as the vocabulary, are skipped over."""
_MOST_TABLES = 100_000
_LOOKED_UP = "per_layer_token_embd.weight"
_LAYER = re.compile(r"blk\.(\d{1,4})\.")
TABLE_ON_DRIVE = 4 * 1024**3
"""From this size on llama.cpp leaves such a table on the drive."""
_SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.IGNORECASE)
MAKERS_OF_PICTURES = frozenset(
    {"flux", "flux2", "sd1", "sd2", "sd3", "sdxl", "lumina2", "z_image", "qwen_image", "krea2", "wan", "ltxv",
     "hunyuan-video", "hidream", "chroma", "cosmos", "minimax_h3"}
)  # fmt: skip
"""Architectures of picture and video models, which Ollama cannot run."""


class NotGguf(Exception):
    """The file is something else, or it is damaged."""


@dataclass(frozen=True)
class Head:
    arch: str
    name: str = ""
    size_label: str = ""
    quantisation: str = ""
    licence: str = ""
    kind: str = "model"
    """`model`, or `mmproj` for the eyes that belong to a model."""
    template: bool = False
    """It brings its own way of holding a conversation. A base model does not."""
    context: int = 0
    more: dict[str, Any] = field(default_factory=dict)


# The numbers llama.cpp writes for how strongly a file is packed.
_PACKED = {
    0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1", 10: "Q2_K", 11: "Q3_K_S",
    12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M", 16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K",
    19: "IQ2_XXS", 20: "IQ2_XS", 21: "Q2_K_S", 22: "IQ3_XS", 23: "IQ3_XXS", 24: "IQ1_S", 25: "IQ4_NL",
    26: "IQ3_S", 27: "IQ3_M", 28: "IQ2_S", 29: "IQ2_M", 30: "IQ4_XS", 31: "IQ1_M", 32: "BF16",
}  # fmt: skip


def _one(file: IO[bytes], form: str) -> Any:
    size = struct.calcsize("<" + form)
    data = file.read(size)
    if len(data) != size:
        raise NotGguf("the file ends too early")
    return struct.unpack("<" + form, data)[0]


def _text(file: IO[bytes], keep: bool = True) -> str:
    size = _one(file, "Q")
    if size > _MOST_TEXT:
        raise NotGguf("a text in it is too long")
    if not keep:
        file.seek(size, 1)
        return ""
    data = file.read(size)
    if len(data) != size:
        raise NotGguf("the file ends too early")
    return data.decode("utf-8", "replace")


def _value(file: IO[bytes], kind: int, keep: bool = True) -> Any:
    if kind == _TEXT:
        return _text(file, keep)
    if kind == _LIST:
        inner, count = _one(file, "I"), _one(file, "Q")
        if count > _MOST_ITEMS:
            raise NotGguf("a list in it is too long")
        keep = keep and count <= _KEPT
        if inner in _PLAIN and not keep:
            file.seek(struct.calcsize("<" + _PLAIN[inner]) * count, 1)
            return None
        found = [_value(file, inner, keep) for _ in range(count)]
        return found if keep else None
    if kind not in _PLAIN:
        raise NotGguf("it holds something unknown")
    return _one(file, _PLAIN[kind])


def _start(file: IO[bytes]) -> tuple[int, dict[str, Any]]:
    """How many tables of weights it has, and what it says about itself. The file then stands at those tables."""
    if file.read(4) != b"GGUF":
        raise NotGguf("it is not a GGUF file")
    if _one(file, "I") not in (2, 3):
        raise NotGguf("it is a GGUF file of a kind that is too old or too new")
    tables, keys = _one(file, "Q"), _one(file, "Q")
    if keys > _MOST_KEYS:
        raise NotGguf("it says too much about itself")
    said: dict[str, Any] = {}
    for _ in range(keys):
        key = _text(file)
        value = _value(file, _one(file, "I"))
        if value is not None:
            said[key] = value
    return tables, said


def _looked_up(piece: Path) -> list[tuple[int, int]]:
    """Where in this one file a table for looking up words lies: from byte, to byte."""
    return [(start, end) for name, start, end in _places(piece) if name == _LOOKED_UP]


def _places(piece: Path) -> list[tuple[str, int, int]]:
    """Where in this one file each table of weights lies: its name, from byte, to byte."""
    with piece.open("rb") as file:
        tables, said = _start(file)
        if tables > _MOST_TABLES:
            raise NotGguf("it has too many tables")
        begins: list[tuple[int, str]] = []
        for _ in range(tables):
            name = _text(file)
            sides = _one(file, "I")
            if sides > 8:
                raise NotGguf("a table in it is damaged")
            file.seek(8 * sides + 4, 1)
            begins.append((_one(file, "Q"), name))
        step = int(said.get("general.alignment") or 32)
        first = -(-file.tell() // step) * step
    size = piece.stat().st_size
    begins.sort()
    ends = [first + at for at, _ in begins[1:]] + [size]
    return [(name, first + at, end) for (at, name), end in zip(begins, ends, strict=True)]


def resting(path: Path) -> int:
    """Bytes that stay on the drive while the model works: a very large table it only looks single words up in.

    llama.cpp reads such a table bit by bit when it is over 4 GB, so it needs neither the card nor the memory.
    """
    found = sum(end - start for piece in shards(path) for start, end in _looked_up(piece))
    return found if found > TABLE_ON_DRIVE else 0


def beside(path: Path) -> int:
    """Bytes of a smaller table of that kind. llama.cpp keeps it in the PC's memory and never puts it on the card."""
    found = sum(end - start for piece in shards(path) for start, end in _looked_up(piece))
    return found if found <= TABLE_ON_DRIVE else 0


@lru_cache(maxsize=256)
def loaded_parts(path: Path, size: int) -> tuple[tuple[int, int], ...]:
    """What of this file is read when the model is loaded, as (from byte, to byte)."""
    parts, at = [], 0
    for start, end in _looked_up(path):
        if end - start > TABLE_ON_DRIVE:
            parts.append((at, start))
            at = end
    return tuple(p for p in (*parts, (at, size)) if p[1] > p[0])


@lru_cache(maxsize=64)
def first_layers(path: Path, size: int, layers: int) -> tuple[tuple[int, int], ...]:
    """Where the first so many layers lie, with the words that the model knows, as (from byte, to byte)."""
    parts: list[tuple[int, int]] = []
    for name, start, end in _places(path):
        layer = _LAYER.match(name)
        wanted = int(layer[1]) < layers if layer else name.startswith("token_embd")
        if wanted and parts and parts[-1][1] == start:
            parts[-1] = (parts[-1][0], end)
        elif wanted:
            parts.append((start, end))
    return tuple(parts)


@lru_cache(maxsize=256)
def tables_on_drive(path: Path, size: int) -> tuple[tuple[int, int], ...]:
    """What of this file is left on the drive, as (from byte, to byte)."""
    return tuple((a, b) for a, b in _looked_up(path) if b - a > TABLE_ON_DRIVE)


def read_head(path: Path) -> Head:
    """Raises NotGguf, or OSError when the file cannot be read."""
    with path.open("rb") as file:
        _, said = _start(file)
    arch = str(said.get("general.architecture") or "")
    if not arch and "split.count" not in said:
        raise NotGguf("it does not say what it is")
    packed = said.get("general.file_type")
    return Head(
        arch=arch,
        name=str(said.get("general.name") or said.get("general.basename") or "").strip(),
        size_label=str(said.get("general.size_label") or ""),
        quantisation=_PACKED.get(packed, "") if isinstance(packed, int) else "",
        licence=str(said.get("general.license") or ""),
        kind="mmproj" if arch == "clip" or said.get("general.type") == "mmproj" else "model",
        template=bool(said.get("tokenizer.chat_template")),
        context=int(said.get(f"{arch}.context_length") or 0),
        more={
            k: v for k, v in said.items() if k.startswith(("general.", "split.")) and not isinstance(v, list)
        },
    )


def shards(path: Path) -> list[Path]:
    """All pieces of a model that was cut into several files, in order. Only the file itself when it was not cut."""
    found = _SHARD.search(path.name)
    if found is None:
        return [path]
    stem, count = path.name[: found.start()], int(found[2])
    return [path.with_name(f"{stem}-{n:05d}-of-{count:05d}.gguf") for n in range(1, count + 1)]


def eyes_beside(path: Path) -> Path | None:
    """The file that lets the model see, when it lies in the same folder: the most exact one a card reads natively."""
    found = sorted(
        (p for p in path.parent.glob("*.gguf") if "mmproj" in p.name.lower() and p != path),
        key=lambda p: ("bf16" not in p.name.lower(), "f16" not in p.name.lower(), p.name),
    )
    return found[0] if found else None
