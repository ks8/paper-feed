from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import httpx

from .base import BaseFetcher, PaperData

if TYPE_CHECKING:
    from ..config import AppConfig

logger = logging.getLogger(__name__)

PWC_API_URL = "https://paperswithcode.com/api/v1/papers/"
ARXIV_ID_RE = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")


def _extract_arxiv_id(url_string: str) -> str | None:
    if not url_string:
        return None
    m = ARXIV_ID_RE.search(url_string)
    return m.group(1) if m else None


def _parse_paper(item: dict) -> PaperData | None:
    title = (item.get("title") or "").strip()
    if not title:
        return None

    arxiv_id = _extract_arxiv_id(item.get("arxiv_id") or item.get("url_abs") or "")
    slug = item.get("id") or item.get("slug") or ""

    if arxiv_id:
        dedup_key = f"arxiv:{arxiv_id}"
        url = f"https://arxiv.org/abs/{arxiv_id}"
        pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"
        source_id = arxiv_id
    elif slug:
        dedup_key = f"pwc:{slug}"
        url = item.get("url_abs") or f"https://paperswithcode.com/paper/{slug}"
        pdf_url = item.get("url_pdf")
        source_id = slug
    else:
        return None

    abstract = (item.get("abstract") or "").strip()
    authors_raw = item.get("authors") or []
    authors = [a if isinstance(a, str) else a.get("name", "") for a in authors_raw]
    authors = [a for a in authors if a]

    published_date = None
    pub = item.get("published") or item.get("date") or ""
    if pub:
        published_date = str(pub)[:10]

    return PaperData(
        dedup_key=dedup_key,
        title=title,
        abstract=abstract,
        authors=authors,
        url=url,
        pdf_url=pdf_url,
        source="paperswithcode",
        source_id=source_id,
        categories=[],
        published_date=published_date,
    )


class PapersWithCodeFetcher(BaseFetcher):
    def __init__(self, config: "AppConfig"):
        self.config = config

    async def fetch(self) -> list[PaperData]:
        # The Papers With Code API (paperswithcode.com/api/v1) now permanently
        # redirects to huggingface.co/papers/trending and is no longer functional.
        # Papers previously discovered via PwC are now surfaced through the
        # HuggingFace Daily Papers fetcher instead.
        logger.info(
            "PapersWithCode source is disabled: their API redirects to HuggingFace. "
            "Papers from this source are now covered by the HuggingFace fetcher."
        )
        return []
