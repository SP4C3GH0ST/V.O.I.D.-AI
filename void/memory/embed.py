"""Canonical memory helpers: local 384-dim pgvector embeddings and secret rejection."""

from __future__ import annotations

import hashlib
import math
import re

EMBEDDING_DIM = 384

_SECRET_PATTERNS = (
    re.compile(
        r"\b(sk-[a-zA-Z0-9]{16,}|sk-(?=[\w-]*\d)[a-zA-Z0-9][\w-]{15,}|gh[opsur]_[a-zA-Z0-9]{20,}|github_pat_\w{20,}|"
        r"AIza[0-9A-Za-z\-_]{20,}|AKIA[0-9A-Z]{16}|xox[abprs]-[\w-]{10,})\b"
    ),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(
        r"\b(password|passwd|api[_\s-]?key|secret[_\s-]?key|access[_\s-]?token|bearer)\s*[:=]\s*\S{6,}", re.I
    ),
)


def looks_like_secret(text: str) -> bool:
    """True when text appears to contain a credential, token, or private key."""
    return any(p.search(text) for p in _SECRET_PATTERNS)


def embed_text(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic, local L2-normalized feature-hashing vector over words, bigrams, and char trigrams."""
    vec = [0.0] * dim
    words = re.findall(r"[a-z0-9]+", text.lower())
    features: list[tuple[str, float]] = []
    for w in words:
        features.append((f"w:{w}", 2.0))
        if len(w) >= 3:
            for i in range(len(w) - 2):
                features.append((f"c:{w[i : i + 3]}", 0.5))
    for i in range(len(words) - 1):
        features.append((f"b:{words[i]}_{words[i + 1]}", 1.5))
    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * weight
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [v / norm for v in vec]
    return vec


def vector_literal(vec: list[float]) -> str:
    """Format a float list as a pgvector literal '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"
