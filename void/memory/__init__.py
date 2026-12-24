"""Phase 4 canonical memory store (pgvector) with scopes, provenance, and secret blocking."""

from void.memory.embed import EMBEDDING_DIM, embed_text, looks_like_secret, vector_literal

__all__ = ["EMBEDDING_DIM", "embed_text", "looks_like_secret", "vector_literal"]
