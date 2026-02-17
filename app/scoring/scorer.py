from __future__ import annotations

import numpy as np


def score_papers(paper_embeddings: np.ndarray, profile_embedding: np.ndarray) -> np.ndarray:
    """Compute cosine similarity scores.

    Since embeddings are L2-normalized, dot product == cosine similarity.

    Args:
        paper_embeddings: shape [n, d], L2-normalized
        profile_embedding: shape [d], L2-normalized

    Returns:
        scores: shape [n], float in [-1, 1], higher = more relevant
    """
    if paper_embeddings.ndim == 1:
        paper_embeddings = paper_embeddings.reshape(1, -1)
    scores = paper_embeddings @ profile_embedding
    return scores.astype(float)
