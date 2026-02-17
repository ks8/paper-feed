from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from .config import AppConfig, compute_profile_hash
from .fetchers.arxiv import ArxivFetcher
from .fetchers.base import PaperData
from .fetchers.huggingface import HuggingFaceFetcher
from .fetchers.paperswithcode import PapersWithCodeFetcher
from .models import FetchLog, Paper
from .scoring.factory import get_embedder
from .scoring.scorer import score_papers
from .sources.google_sheet import fetch_liked_papers, load_cached_liked_papers

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def deduplicate(papers: list[PaperData], db: Session) -> list[PaperData]:
    """Return only papers not already in the database."""
    if not papers:
        return []
    keys = [p.dedup_key for p in papers]
    existing = {
        row[0]
        for row in db.query(Paper.dedup_key).filter(Paper.dedup_key.in_(keys)).all()
    }
    new_papers = [p for p in papers if p.dedup_key not in existing]
    logger.info(
        "Deduplication: %d total, %d already seen, %d new",
        len(papers),
        len(existing),
        len(new_papers),
    )
    return new_papers


def store_papers(papers: list[PaperData], db: Session) -> int:
    """Insert papers using INSERT OR IGNORE semantics. Returns count inserted."""
    if not papers:
        return 0
    inserted = 0
    for p in papers:
        existing = db.query(Paper).filter_by(dedup_key=p.dedup_key).first()
        if existing:
            continue
        paper = Paper(
            dedup_key=p.dedup_key,
            title=p.title,
            abstract=p.abstract,
            authors=json.dumps(p.authors) if p.authors else None,
            url=p.url,
            pdf_url=p.pdf_url,
            source=p.source,
            source_id=p.source_id,
            categories=json.dumps(p.categories) if p.categories else None,
            published_date=p.published_date,
            fetched_at=_now_utc(),
            score=p.score,
            score_version=1,
        )
        db.add(paper)
        inserted += 1
    db.commit()
    return inserted


def rescore_all_papers(config: AppConfig, db: Session) -> int:
    """Re-score every paper in the database. Called when profile changes."""
    logger.info("Re-scoring all papers in the database...")
    embedder = get_embedder(config)

    paragraphs = [p.strip() for p in config.profile.interests.split("\n\n") if p.strip()]
    examples = config.profile.liked_examples or []

    # Merge cached Google Sheet liked papers into examples (sync — no network call)
    sheet_papers = load_cached_liked_papers(config)
    if sheet_papers:
        examples = examples + [f"{p['title']}. {p['abstract']}" for p in sheet_papers]

    profile_emb = embedder.build_profile_embedding(paragraphs, examples)

    papers = db.query(Paper).all()
    if not papers:
        return 0

    texts = [f"{p.title}. {p.abstract or ''}" for p in papers]
    paper_embs = embedder.embed(texts)
    scores = score_papers(paper_embs, profile_emb)

    # Build topic embeddings for re-scoring
    topic_embeddings = {}
    if config.topics:
        for topic in config.topics:
            t_paragraphs = [p.strip() for p in topic.interests.split("\n\n") if p.strip()]
            t_examples = topic.liked_examples or []
            topic_embeddings[topic.id] = embedder.build_profile_embedding(t_paragraphs, t_examples)

    boosted_authors_lower = [a.lower() for a in config.boosting.authors]

    for i, (paper, score) in enumerate(zip(papers, scores)):
        paper.score = float(score)
        paper.raw_score = None
        paper.is_boosted = 0
        paper.score_version = 1

        # Topic scores
        if topic_embeddings:
            scores_dict = {}
            for tid, t_emb in topic_embeddings.items():
                scores_dict[tid] = float(float(paper_embs[i:i+1] @ t_emb))
            paper.topic_scores = json.dumps(scores_dict)
            paper.primary_topic = max(scores_dict, key=scores_dict.get)
        else:
            paper.topic_scores = None
            paper.primary_topic = None

        # Author boosting
        if boosted_authors_lower:
            paper_authors = json.loads(paper.authors or "[]")
            match = any(
                ba in author.lower()
                for author in paper_authors
                for ba in boosted_authors_lower
            )
            if match:
                paper.raw_score = paper.score
                paper.score = min(float(paper.score or 0) * config.boosting.boost_factor, 1.0)
                paper.is_boosted = 1

    db.commit()
    logger.info("Re-scored %d papers.", len(papers))
    return len(papers)


async def run_daily_fetch(config: AppConfig, db: Session) -> FetchLog:
    """Main pipeline: fetch → dedupe → score → (enrich) → store."""
    log = FetchLog(started_at=_now_utc(), status="running")
    db.add(log)
    db.commit()

    try:
        all_papers: list[PaperData] = []

        # --- Fetch ---
        if config.sources.arxiv.enabled:
            fetcher = ArxivFetcher(config)
            papers = await fetcher.fetch()
            logger.info("arXiv: fetched %d papers", len(papers))
            all_papers.extend(papers)

        if config.sources.huggingface.enabled:
            fetcher = HuggingFaceFetcher(config)
            papers = await fetcher.fetch()
            logger.info("HuggingFace: fetched %d papers", len(papers))
            all_papers.extend(papers)

        if config.sources.paperswithcode.enabled:
            fetcher = PapersWithCodeFetcher(config)
            papers = await fetcher.fetch()
            logger.info("PapersWithCode: fetched %d papers", len(papers))
            all_papers.extend(papers)

        log.papers_found = len(all_papers)

        # --- Deduplicate ---
        new_papers = deduplicate(all_papers, db)
        log.papers_new = len(new_papers)

        if not new_papers:
            log.status = "success"
            log.finished_at = _now_utc()
            db.commit()
            return log

        # --- Score ---
        embedder = get_embedder(config)
        paragraphs = [p.strip() for p in config.profile.interests.split("\n\n") if p.strip()]
        examples = config.profile.liked_examples or []

        # Merge Google Sheet liked papers into examples
        if config.sources.google_sheet.enabled:
            sheet_papers = await fetch_liked_papers(config)
            if sheet_papers:
                examples = examples + [f"{p['title']}. {p['abstract']}" for p in sheet_papers]

        profile_emb = embedder.build_profile_embedding(paragraphs, examples)

        texts = [f"{p.title}. {p.abstract or ''}" for p in new_papers]
        paper_embs = embedder.embed(texts)
        scores = score_papers(paper_embs, profile_emb)

        for paper, score in zip(new_papers, scores):
            paper.score = float(score)

        log.papers_scored = len(new_papers)

        # --- Topic scoring ---
        if config.topics:
            topic_embeddings = {}
            for topic in config.topics:
                t_paragraphs = [p.strip() for p in topic.interests.split("\n\n") if p.strip()]
                t_examples = topic.liked_examples or []
                topic_embeddings[topic.id] = embedder.build_profile_embedding(t_paragraphs, t_examples)

            for i, paper in enumerate(new_papers):
                scores_dict = {}
                for tid, t_emb in topic_embeddings.items():
                    scores_dict[tid] = float(float(paper_embs[i:i+1] @ t_emb))
                paper.topic_scores = json.dumps(scores_dict)
                paper.primary_topic = max(scores_dict, key=scores_dict.get) if scores_dict else None

        # --- Author boosting ---
        boosted_authors_lower = [a.lower() for a in config.boosting.authors]
        if boosted_authors_lower:
            for paper in new_papers:
                paper_authors = json.loads(paper.authors or "[]")
                match = any(
                    ba in author.lower()
                    for author in paper_authors
                    for ba in boosted_authors_lower
                )
                if match:
                    paper.raw_score = paper.score
                    paper.score = min(float(paper.score or 0) * config.boosting.boost_factor, 1.0)
                    paper.is_boosted = 1

        # --- Optional cross-encoder reranking ---
        if config.scoring.reranker_enabled:
            from .scoring.reranker import rerank_papers
            new_papers = rerank_papers(new_papers, paragraphs, config.scoring.reranker_top_k)

        # --- Store ---
        store_papers(new_papers, db)

        # --- Optional Claude enrichment ---
        if config.enrichment.claude_enabled:
            api_key = config.enrichment.claude_api_key or ""
            if api_key:
                from .enrichment.claude_enricher import enrich_top_papers
                n = await enrich_top_papers(
                    db=db,
                    config=config,
                    top_n=config.enrichment.enrich_top_n,
                )
                log.papers_enriched = n

        log.status = "success"
        log.finished_at = _now_utc()
        db.commit()
        logger.info(
            "Fetch complete: %d found, %d new, %d scored",
            log.papers_found,
            log.papers_new,
            log.papers_scored,
        )

    except Exception as exc:
        logger.exception("Pipeline error: %s", exc)
        log.status = "error"
        log.error_msg = str(exc)
        log.finished_at = _now_utc()
        db.commit()
        raise

    return log
