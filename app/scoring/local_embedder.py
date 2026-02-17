from __future__ import annotations

import logging

import numpy as np

from .base import BaseEmbedder

logger = logging.getLogger(__name__)


class LocalEmbedder(BaseEmbedder):
    """Sentence-transformers embedder. Downloads model on first use (~80MB default)."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self._model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            logger.info(
                "Loading local embedding model '%s' (downloading if first use)...",
                self._model_name,
            )
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self._model_name)
            logger.info("Model loaded.")
        return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 384))
        model = self._get_model()
        # normalize_embeddings=True → L2-normalized output
        embeddings = model.encode(
            texts,
            batch_size=64,
            show_progress_bar=False,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        return np.array(embeddings)
