"""What V.O.I.D. makes pictures with. Every file is pinned by size and SHA-256, wherever it comes from."""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Part:
    """One file of a model. `role` is the engine's name for it."""

    role: str
    folder: str
    name: str
    size: int
    sha256: str
    url: str


@dataclass(frozen=True)
class PictureModel:
    id: str
    name: str
    maker: str
    about: str
    licence: str
    licence_url: str
    parts: tuple[Part, ...]
    steps: int
    guidance: float
    method: str

    @property
    def size(self) -> int:
        return sum(p.size for p in self.parts)


@dataclass(frozen=True)
class Build:
    """The engine, a program of its own that V.O.I.D. fetches once and runs only while it makes a picture."""

    name: str
    version: str
    licence: str
    page: str
    url: str
    size: int
    sha256: str
    program: str


_KREA = "https://huggingface.co/Comfy-Org/Krea2/resolve/main"

KREA_2 = PictureModel(
    id="krea2-turbo",
    name="Krea 2 Turbo",
    maker="Krea",
    about="Photos, art and lettering at up to 2048 pixels",
    licence="Krea 2 Community License",
    licence_url="https://huggingface.co/krea/Krea-2-Turbo/blob/main/LICENSE.pdf",
    parts=(
        Part(
            "diffusion_model",
            "diffusion_models",
            "krea2_turbo_fp8_scaled.safetensors",
            13_141_730_784,
            "eb4dd8c612cfd10f64f25b057e6e6bbcb5737c94a7372177e456dbf7579502f1",
            f"{_KREA}/diffusion_models/krea2_turbo_fp8_scaled.safetensors",
        ),
        Part(
            "llm",
            "text_encoders",
            "qwen3vl_4b_fp8_scaled.safetensors",
            5_242_467_968,
            "54bd5144df0bbc25dd6ccadfcb826b521445a1b06ae5a42570bdd2974ca87094",
            f"{_KREA}/text_encoders/qwen3vl_4b_fp8_scaled.safetensors",
        ),
        Part(
            "vae",
            "vae",
            "qwen_image_vae.safetensors",
            253_806_246,
            "a70580f0213e67967ee9c95f05bb400e8fb08307e017a924bf3441223e023d1f",
            f"{_KREA}/vae/qwen_image_vae.safetensors",
        ),
    ),
    steps=8,
    guidance=1.0,
    method="euler",
)

MODEL = KREA_2

_RELEASE = "master-1352-400a530"

# The Vulkan build is small and runs on NVIDIA, AMD and Intel cards alike.
ENGINES: dict[str, Build] = {
    "win32": Build(
        name="stable-diffusion.cpp",
        version=_RELEASE,
        licence="MIT",
        page="https://github.com/leejet/stable-diffusion.cpp",
        url=f"https://github.com/leejet/stable-diffusion.cpp/releases/download/{_RELEASE}/"
        "sd-master-400a530-bin-win-vulkan-x64.zip",
        size=23_999_917,
        sha256="8deed846e8ca3d3aff009f64bbde37b23719b9484e8fd091382640bfecce694a",
        program="sd-server.exe",
    )
}


def engine_for(platform: str = sys.platform) -> Build | None:
    return ENGINES.get(platform)
