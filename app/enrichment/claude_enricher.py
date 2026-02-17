from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..config import AppConfig
    from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

PROMPT_TEMPLATE = """\
You are a research assistant helping a researcher stay on top of new papers.

The researcher's interests:
{interests}

Paper title: {title}
Abstract: {abstract}

In 2-3 sentences, explain why this paper is or isn't relevant to the researcher's interests.
Be specific — mention which aspect of their interests it touches. Be concise."""


async def enrich_top_papers(
    db: "Session",
    config: "AppConfig",
    top_n: int = 5,
) -> int:
    """Generate relevance summaries for the top N unenriched papers using Claude."""
    from ..models import Paper

    api_key = config.enrichment.claude_api_key
    if not api_key:
        logger.warning("Claude enrichment enabled but no API key set.")
        return 0

    papers = (
        db.query(Paper)
        .filter(Paper.relevance_summary.is_(None))
        .filter(Paper.score.isnot(None))
        .order_by(Paper.score.desc())
        .limit(top_n)
        .all()
    )

    if not papers:
        return 0

    import anthropic
    client = anthropic.AsyncAnthropic(api_key=api_key)
    enriched = 0

    for paper in papers:
        try:
            prompt = PROMPT_TEMPLATE.format(
                interests=config.profile.interests[:1000],
                title=paper.title,
                abstract=(paper.abstract or "")[:1500],
            )
            message = await client.messages.create(
                model=config.enrichment.claude_model,
                max_tokens=256,
                messages=[{"role": "user", "content": prompt}],
            )
            summary = message.content[0].text.strip()
            paper.relevance_summary = summary
            paper.enriched_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            db.commit()
            enriched += 1
            logger.debug("Enriched paper %d: %s", paper.id, paper.title[:60])
        except Exception as exc:
            logger.warning("Claude enrichment failed for paper %d: %s", paper.id, exc)

    logger.info("Enriched %d papers with Claude summaries.", enriched)
    return enriched
