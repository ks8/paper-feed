from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..fetchers.base import PaperData

logger = logging.getLogger(__name__)

_cross_encoder = None
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-12-v2"


def _get_cross_encoder():
    global _cross_encoder
    if _cross_encoder is None:
        logger.info("Loading cross-encoder model '%s'...", RERANKER_MODEL)
        from sentence_transformers import CrossEncoder
        _cross_encoder = CrossEncoder(RERANKER_MODEL)
        logger.info("Cross-encoder loaded.")
    return _cross_encoder


def rerank_papers(
    papers: list["PaperData"],
    profile_paragraphs: list[str],
    top_k: int = 50,
) -> list["PaperData"]:
    """Re-score top_k papers using a cross-encoder for higher accuracy.

    Takes the top_k bi-encoder candidates, runs each
    (profile_paragraph, paper_abstract) pair through the cross-encoder,
    and averages scores across paragraphs. Only the top_k are reranked;
    papers outside that set keep their original bi-encoder scores.

    Returns the full list with updated scores, sorted descending.
    """
    if not papers or not profile_paragraphs:
        return papers

    # Sort by existing bi-encoder score
    sorted_papers = sorted(papers, key=lambda p: p.score or 0.0, reverse=True)
    to_rerank = sorted_papers[:top_k]
    rest = sorted_papers[top_k:]

    cross_encoder = _get_cross_encoder()
    query = " ".join(profile_paragraphs[:3])  # use first few paragraphs as query

    pairs = [
        (query, f"{p.title}. {p.abstract or ''}")
        for p in to_rerank
    ]
    scores = cross_encoder.predict(pairs, show_progress_bar=False)

    # Normalize scores to [0, 1] range
    import numpy as np
    scores = np.array(scores, dtype=float)
    if scores.max() > scores.min():
        scores = (scores - scores.min()) / (scores.max() - scores.min())

    for paper, score in zip(to_rerank, scores):
        paper.score = float(score)

    reranked = sorted(to_rerank, key=lambda p: p.score or 0.0, reverse=True)
    logger.info("Cross-encoder reranked %d papers.", len(reranked))
    return reranked + rest
