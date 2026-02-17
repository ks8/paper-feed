from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np


class BaseEmbedder(ABC):
    @abstractmethod
    def embed(self, texts: list[str]) -> np.ndarray:
        """Returns shape [n, embedding_dim], L2-normalized."""
        ...

    def build_profile_embedding(
        self, paragraphs: list[str], examples: list[str]
    ) -> np.ndarray:
        """Embed each piece separately, average, re-normalize.

        Splitting into paragraphs avoids hitting token limits and produces
        better coverage than stuffing everything into one string.
        """
        all_texts = [t for t in (paragraphs + examples) if t.strip()]
        if not all_texts:
            raise ValueError("Profile has no text to embed.")
        embeddings = self.embed(all_texts)
        profile = embeddings.mean(axis=0)
        norm = np.linalg.norm(profile)
        if norm < 1e-10:
            return profile
        return profile / norm
