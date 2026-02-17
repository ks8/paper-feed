from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import TYPE_CHECKING

import httpx

from .base import BaseFetcher, PaperData

if TYPE_CHECKING:
    from ..config import AppConfig

logger = logging.getLogger(__name__)

# HuggingFace Daily Papers JSON API — returns today's curated papers.
# Optionally pass ?date=YYYY-MM-DD to fetch a specific day.
HF_API_URL = "https://huggingface.co/api/daily_papers"


def _parse_item(item: dict) -> PaperData | None:
    paper = item.get("paper") or {}
    arxiv_id = (paper.get("id") or "").strip()
    title = (paper.get("title") or "").strip()
    if not arxiv_id or not title:
        return None

    abstract = (paper.get("summary") or "").strip()
    published_at = paper.get("publishedAt") or ""
    published_date = published_at[:10] if published_at else None

    authors_raw = paper.get("authors") or []
    authors = [a.get("name", "") for a in authors_raw if isinstance(a, dict)]
    authors = [a for a in authors if a]

    return PaperData(
        dedup_key=f"arxiv:{arxiv_id}",
        title=title,
        abstract=abstract,
        authors=authors,
        url=f"https://arxiv.org/abs/{arxiv_id}",
        pdf_url=f"https://arxiv.org/pdf/{arxiv_id}",
        source="huggingface",
        source_id=arxiv_id,
        categories=[],
        published_date=published_date,
    )


class HuggingFaceFetcher(BaseFetcher):
    def __init__(self, config: "AppConfig"):
        self.config = config

    async def fetch(self) -> list[PaperData]:
        papers: dict[str, PaperData] = {}
        # Fetch today and yesterday to avoid missing papers near midnight
        dates_to_fetch = [date.today(), date.today() - timedelta(days=1)]
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            for fetch_date in dates_to_fetch:
                try:
                    resp = await client.get(
                        HF_API_URL,
                        params={"date": fetch_date.isoformat()},
                        headers={"User-Agent": "RSS-Papers-Feed/1.0"},
                    )
                    resp.raise_for_status()
                    items = resp.json()
                    for item in items:
                        paper = _parse_item(item)
                        if paper and paper.dedup_key not in papers:
                            papers[paper.dedup_key] = paper
                    logger.debug("HuggingFace %s: %d papers", fetch_date, len(items))
                except Exception as exc:
                    logger.warning("HuggingFace fetch error (%s): %s", fetch_date, exc)

        return list(papers.values())
