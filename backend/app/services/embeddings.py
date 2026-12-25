from __future__ import annotations

import math
import re
from functools import lru_cache
from hashlib import sha256
from typing import Protocol

from ..core.config import get_settings


class EmbeddingProvider(Protocol):
    """Turns text into vectors.

    `name` is stored with every vector. Vectors from providers with different
    names are never compared.
    """

    name: str
    dimensions: int
    # Share of the retrieval score that comes from vector similarity.
    # The rest comes from the share of query words found in the chunk.
    semantic_weight: float

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class DeterministicProvider:
    """Hashed bag of words. It needs no model, but only matches exact words."""

    name = "deterministic-local"
    dimensions = 32
    semantic_weight = 0.25

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        tokens = re.findall(r"[a-z0-9]+", text.lower())
        for token in tokens:
            digest = sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:2], "big") % self.dimensions
            sign = 1.0 if digest[2] % 2 == 0 else -1.0
            vector[index] += sign

        norm = math.sqrt(sum(value * value for value in vector))
        if norm:
            vector = [value / norm for value in vector]
        return vector


class SemanticProvider:
    """A sentence embedding model that runs on this machine through fastembed.

    The model is downloaded from the Hugging Face Hub on first use. After that
    no text leaves the machine and no API key is needed.
    """

    semantic_weight = 0.7

    def __init__(self, model_name: str) -> None:
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise RuntimeError(
                "EMBEDDING_PROVIDER=semantic needs an extra package. "
                "Run: pip install -r requirements-semantic.txt"
            ) from exc
        self._model = TextEmbedding(model_name)
        self.name = f"fastembed:{model_name}"
        self.dimensions = self._model.embedding_size

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.embed(texts)] if texts else []


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    """The provider chosen in the settings. A model is loaded only once."""
    settings = get_settings()
    if settings.EMBEDDING_PROVIDER == "semantic":
        return SemanticProvider(settings.EMBEDDING_MODEL)
    return DeterministicProvider()


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)
