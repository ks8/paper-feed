from __future__ import annotations

import asyncio
import logging
import re
from typing import TYPE_CHECKING

import feedparser
import httpx

from .base import BaseFetcher, PaperData

if TYPE_CHECKING:
    from ..config import AppConfig

logger = logging.getLogger(__name__)

ARXIV_RSS_URL = "https://rss.arxiv.org/rss/{category}"
ARXIV_ID_RE = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")


def _extract_arxiv_id(entry) -> str | None:
    """Extract arXiv ID from an RSS entry."""
    # entry.id is typically like http://arxiv.org/abs/2401.12345v1
    link = getattr(entry, "id", "") or getattr(entry, "link", "")
    m = ARXIV_ID_RE.search(link)
    if m:
        return m.group(1)
    return None


def _parse_entry(entry) -> PaperData | None:
    arxiv_id = _extract_arxiv_id(entry)
    if not arxiv_id:
        return None

    title = getattr(entry, "title", "").strip()
    if not title:
        return None

    abstract = ""
    summary = getattr(entry, "summary", "") or ""
    # Strip HTML tags
    abstract = re.sub(r"<[^>]+>", "", summary).strip()

    authors_raw = getattr(entry, "authors", []) or []
    authors = []
    for a in authors_raw:
        name = getattr(a, "name", "") if hasattr(a, "name") else str(a)
        if name:
            authors.append(name.strip())

    # Tags / categories
    tags = getattr(entry, "tags", []) or []
    categories = [t.get("term", "") for t in tags if t.get("term")]

    published = getattr(entry, "published", None) or getattr(entry, "updated", None)
    published_date = None
    if published:
        try:
            import email.utils
            import time
            ts = email.utils.parsedate_to_datetime(published)
            published_date = ts.strftime("%Y-%m-%d")
        except Exception:
            published_date = str(published)[:10]

    url = f"https://arxiv.org/abs/{arxiv_id}"
    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"

    return PaperData(
        dedup_key=f"arxiv:{arxiv_id}",
        title=title,
        abstract=abstract,
        authors=authors,
        url=url,
        pdf_url=pdf_url,
        source="arxiv",
        source_id=arxiv_id,
        categories=categories,
        published_date=published_date,
    )


class ArxivFetcher(BaseFetcher):
    def __init__(self, config: "AppConfig"):
        self.config = config

    async def fetch(self) -> list[PaperData]:
        cfg = self.config.sources.arxiv
        delay = cfg.delay_between_requests_seconds
        papers: dict[str, PaperData] = {}  # dedup_key → paper

        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            for i, category in enumerate(cfg.categories):
                if i > 0:
                    await asyncio.sleep(delay)
                url = ARXIV_RSS_URL.format(category=category)
                try:
                    logger.debug("Fetching arXiv RSS: %s", url)
                    resp = await client.get(url, headers={"User-Agent": "RSS-Papers-Feed/1.0"})
                    resp.raise_for_status()
                    feed = feedparser.parse(resp.text)
                    for entry in feed.entries:
                        paper = _parse_entry(entry)
                        if paper and paper.dedup_key not in papers:
                            papers[paper.dedup_key] = paper
                    logger.debug("arXiv %s: %d entries", category, len(feed.entries))
                except Exception as exc:
                    logger.warning("arXiv %s fetch error: %s", category, exc)

        return list(papers.values())
