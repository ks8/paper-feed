from __future__ import annotations

import logging

import numpy as np

from .base import BaseEmbedder

logger = logging.getLogger(__name__)


class VoyageEmbedder(BaseEmbedder):
    """Voyage AI embedder — better quality for scientific/technical text."""

    def __init__(self, api_key: str, model: str = "voyage-3"):
        self._api_key = api_key
        self._model = model
        self._client = None

    def _get_client(self):
        if self._client is None:
            import voyageai
            self._client = voyageai.Client(api_key=self._api_key)
        return self._client

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 1024))
        client = self._get_client()

        # Voyage API has a batch limit; process in chunks
        chunk_size = 128
        all_embeddings = []
        for i in range(0, len(texts), chunk_size):
            chunk = texts[i : i + chunk_size]
            result = client.embed(chunk, model=self._model, input_type="document")
            all_embeddings.extend(result.embeddings)

        embeddings = np.array(all_embeddings, dtype=np.float32)
        # L2-normalize
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        norms = np.where(norms < 1e-10, 1.0, norms)
        return embeddings / norms
