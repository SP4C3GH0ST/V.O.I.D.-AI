"""What V.O.I.D. makes pictures and videos with. V.O.I.D. ships none of it: the owner fetches what they want.

Every file is pinned by its place, its size and its SHA-256, wherever it comes from.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Literal

Kind = Literal["picture", "video"]
"""What it makes."""
Role = Literal["diffusion_model", "llm", "vae", "audio_vae", "connector", "adapter", "cutter"]
"""What a file is for the engine. An adapter makes the model need fewer steps. V.O.I.D. itself runs a cutter."""


@dataclass(frozen=True)
class Part:
    """One file of a model. `role` is the engine's name for it."""

    role: Role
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
    kind: Kind = "picture"
    terms: str = ""
    """What the licence asks of the owner, in one sentence. "" when every use is free."""
    barred: frozenset[str] = frozenset()
    """Countries whose people the licence leaves out, by their two letters."""
    edits: bool = False
    """It changes a picture it is given, instead of painting a new one from words."""
    card_gb: float = 6.0
    """The smallest graphics card on which it is worth the wait."""
    fps: int = 0
    """Pictures a second, for a video model."""
    flags: tuple[str, ...] = ()
    """What the engine is told for this model alone."""
    engine: bool = True
    """False: V.O.I.D. runs it itself, on the processor, without the picture engine."""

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


CUTTER = PictureModel(
    id="isnet",
    name="ISNet",
    maker="Xuebin Qin and others, packed by IMG.LY",
    about="Cuts people and things out of photos, for thumbnails.",
    licence="MIT licence",
    licence_url="https://huggingface.co/imgly/isnet-general-onnx",
    parts=(
        Part(
            "cutter",
            "cutter",
            "isnet-general.onnx",
            176_149_806,
            "cc2c9f5c1751b9737cb81e708ff0c5e9542c2205daed22418a4fd2ab5d4c481a",
            "https://huggingface.co/imgly/isnet-general-onnx/resolve/440dea96dd4a3b06bbbf5abec3e26569dd7ec49f/onnx/model.onnx",
        ),
    ),
    steps=1,
    guidance=0.0,
    method="",
    card_gb=0.0,
    engine=False,
)
"""Not among `MODELS`: it paints nothing, so nobody has to choose it."""

_KREA = "https://huggingface.co/Comfy-Org/Krea-2/resolve/588feaf955b08b9ac4723eeb751752ab045dba71"

KREA_2 = PictureModel(
    id="krea2-turbo",
    name="Krea 2 Turbo",
    maker="Krea",
    about="The most natural photos, art and lettering",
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
    terms="Free to use, and for business below 1 million US dollars of yearly revenue. The pictures are yours.",
    card_gb=10.0,
)

_Z_IMAGE = "https://huggingface.co/Comfy-Org/z_image_turbo/resolve/6fc90a3b1b653e935a0d175e260736de25b84df5/split_files"
_QWEN_4B = Part(
    "llm",
    "text_encoders",
    "Qwen3-4B-Q8_0.gguf",
    4_280_404_704,
    "8c2f07f26af9747e41988551106f149b03eb9b5cb6df636027b6bf6278473300",
    "https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/bc640142c66e1fdd12af0bd68f40445458f3869b/Qwen3-4B-Q8_0.gguf",
)
Z_IMAGE = PictureModel(
    id="z-image-turbo",
    name="Z-Image Turbo",
    maker="Alibaba",
    about="Photos and lettering, free for every use, also on a small graphics card",
    licence="Apache 2.0",
    licence_url="https://huggingface.co/Tongyi-MAI/Z-Image-Turbo",
    parts=(
        Part(
            "diffusion_model",
            "diffusion_models",
            "z_image_turbo-Q8_0.gguf",
            6_577_440_704,
            "df1c5baa86d1398c979495a6072dbcee79444fdb884a2445582ba0769c44e9a1",
            "https://huggingface.co/leejet/Z-Image-Turbo-GGUF/resolve/"
            "c61c0e422dc8b541b7548cf33a4ef8302b0f8085/z_image_turbo-Q8_0.gguf",
        ),
        _QWEN_4B,
        Part(
            "vae",
            "vae",
            "ae.safetensors",
            335_304_388,
            "afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38",
            f"{_Z_IMAGE}/vae/ae.safetensors",
        ),
    ),
    steps=8,
    guidance=1.0,
    method="euler",
)

FLUX_2_KLEIN = PictureModel(
    id="flux2-klein-4b",
    name="FLUX.2 klein 4B",
    maker="Black Forest Labs",
    about="Changes a picture that is there and keeps the rest of it; paints in seconds",
    licence="Apache 2.0",
    licence_url="https://huggingface.co/black-forest-labs/FLUX.2-klein-4B",
    parts=(
        Part(
            "diffusion_model",
            "diffusion_models",
            "flux-2-klein-4b-Q8_0.gguf",
            4_300_629_440,
            "0bba6951258ec8f92d51114a8fa13e66828297bfff58a738f52729b3ef66fa28",
            "https://huggingface.co/leejet/FLUX.2-klein-4B-GGUF/resolve/"
            "3b1f5a9dc3abb32238b053aeb3d823c30afdacbd/flux-2-klein-4b-Q8_0.gguf",
        ),
        _QWEN_4B,
        Part(
            "vae",
            "vae",
            "flux2-vae.safetensors",
            336_211_292,
            "868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3",
            "https://huggingface.co/Comfy-Org/flux2-klein-4B/resolve/"
            "5b3abca5c0dc1ecd4eaf3340868d09063fc1c965/split_files/vae/flux2-vae.safetensors",
        ),
    ),
    steps=4,
    guidance=1.0,
    method="euler",
    edits=True,
)

_H3 = "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/7361244d1a5a44bb6d1b3e72b9b2fe3d7bba968e"
_EUROPEAN_UNION = "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE"
MINIMAX_H3 = PictureModel(
    id="minimax-h3",
    name="MiniMax H3",
    maker="MiniMax",
    about="Videos with their own sound, from words or from a picture",
    licence="MiniMax H3 Community License",
    licence_url="https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE",
    parts=(
        Part(
            "diffusion_model",
            "diffusion_models",
            "minimax_h3_fl2va_pruned-Q4_K_M.gguf",
            11_420_663_904,
            "dd948e08ad0ba3c71bd42f368e283dd82e790f5122a63b276e22a3e0283d0c10",
            "https://huggingface.co/leejet/MiniMax-H3-GGUF/resolve/"
            "eee1dd2f05b755b28bd1b785925cbfeebfcba9d9/minimax_h3_fl2va_pruned-Q4_K_M.gguf",
        ),
        KREA_2.parts[1],
        Part(
            "connector",
            "text_encoders",
            "mmh3-4b-ClipProj-v3.1.safetensors",
            26_256_128,
            "0184e5c8d666a131962506d21949c2d8a8c6f33445b7b5e347e9a7e0a5baa819",
            "https://huggingface.co/NicoLab28/ClipProj-MiniMax-H3/resolve/"
            "2ebdbcdc27a29a9607efdb221a9afcb9a0cdd808/mmh3-4b-ClipProj-v3.1.safetensors",
        ),
        Part(
            "vae",
            "vae",
            "minimax_h3_video_vae_int8_convrot.safetensors",
            2_811_065_184,
            "52a2c8c73583c86e4f41cdcce3a6ad0ea562987bc0bf3d60a0cef5f5c8e60c0e",
            f"{_H3}/vae/minimax_h3_video_vae_int8_convrot.safetensors",
        ),
        Part(
            "audio_vae",
            "vae",
            "minimax_h3_audio_vae_fp32.safetensors",
            605_254_808,
            "8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48",
            f"{_H3}/vae/minimax_h3_audio_vae_fp32.safetensors",
        ),
        Part(
            "adapter",
            "loras",
            "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors",
            1_956_192_992,
            "c396a9a06f58399e9df9754b18299818d84a2ddd371724ba48fe4a41221437dc",
            f"{_H3}/loras/minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors",
        ),
    ),
    steps=4,
    guidance=1.0,
    method="euler",
    kind="video",
    terms=(
        "Not for use in the European Union, the United Kingdom, South Korea or the United States. Elsewhere free, "
        "also for business below 20 million US dollars of yearly revenue. When you publish a video, say AI made it."
    ),
    barred=frozenset({*_EUROPEAN_UNION.split(), "GB", "KR", "US"}),
    card_gb=12.0,
    fps=24,
    # Smaller pieces of work at a time: a long video otherwise overfills a 16 GB card and takes twice as long.
    flags=("--model-args", "minimax_h3_attn_chunk_budget=0.5"),
)

MODELS: tuple[PictureModel, ...] = (KREA_2, Z_IMAGE, FLUX_2_KLEIN, MINIMAX_H3)
"""Best first among those that do the same."""
OFFERED = (Z_IMAGE, MINIMAX_H3)
"""What a PC without any is offered: for pictures one that is free for every use."""


def model_named(name: str) -> PictureModel | None:
    return next((m for m in MODELS if m.id == name), None)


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
