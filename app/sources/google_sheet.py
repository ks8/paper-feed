from __future__ import annotations

import json
import logging
import re
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from ..config import AppConfig

logger = logging.getLogger(__name__)

SHEET_HTML_URL = "https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=html"
ARXIV_SEARCH_URL = "https://export.arxiv.org/search/?id_list={id}&start=0&max_results=1"
ARXIV_ID_RE = re.compile(r"\d{4}\.\d{4,5}(?:v\d+)?")


class _TableParser(HTMLParser):
    """Minimal HTML parser that extracts rows of (text, href) cells from a table."""

    def __init__(self):
        super().__init__()
        self.rows: list[list[dict]] = []  # list of rows; each row = list of {text, href}
        self._in_cell = False
        self._current_row: list[dict] = []
        self._current_cell: dict = {"text": "", "href": ""}

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag == "tr":
            self._current_row = []
        elif tag in ("td", "th"):
            self._in_cell = True
            self._current_cell = {"text": "", "href": ""}
        elif tag == "a" and self._in_cell:
            self._current_cell["href"] = attrs_dict.get("href", "")

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self._in_cell = False
            self._current_row.append(self._current_cell)
        elif tag == "tr":
            if self._current_row:
                self.rows.append(self._current_row)

    def handle_data(self, data):
        if self._in_cell:
            self._current_cell["text"] += data


def _extract_arxiv_id(url: str) -> str | None:
    if not url:
        return None
    m = ARXIV_ID_RE.search(url)
    return m.group(0) if m else None


async def _fetch_arxiv_abstract(arxiv_id: str) -> dict | None:
    """Fetch title and abstract for a single arXiv paper."""
    url = ARXIV_SEARCH_URL.format(id=arxiv_id)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            text = resp.text
    except Exception as exc:
        logger.warning("Failed to fetch arXiv abstract for %s: %s", arxiv_id, exc)
        return None

    # Parse Atom XML — simple regex is sufficient for this structured format
    title_m = re.search(r"<title>(.*?)</title>", text, re.DOTALL)
    abstract_m = re.search(r"<summary>(.*?)</summary>", text, re.DOTALL)
    if not title_m or not abstract_m:
        return None

    title = re.sub(r"\s+", " ", title_m.group(1).strip())
    abstract = re.sub(r"\s+", " ", abstract_m.group(1).strip())
    # Skip the feed-level title ("ArXiv Query: ...")
    if title.lower().startswith("arxiv query"):
        # The second <title> is the paper title
        all_titles = re.findall(r"<title>(.*?)</title>", text, re.DOTALL)
        if len(all_titles) >= 2:
            title = re.sub(r"\s+", " ", all_titles[1].strip())
        else:
            return None

    return {"title": title, "abstract": abstract}


async def fetch_liked_papers(config: "AppConfig") -> list[dict]:
    """
    Fetch arXiv papers referenced in a public Google Sheet.

    Returns a list of {"title": str, "abstract": str, "arxiv_id": str}.
    Results are cached to avoid redundant arXiv API calls across runs.
    """
    gs = config.sources.google_sheet
    if not gs.enabled or not gs.sheet_id:
        return []

    # --- Load cache ---
    cache_path = Path(gs.cache_file)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache: dict[str, dict] = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text())
        except Exception:
            cache = {}

    # --- Fetch HTML export ---
    html_url = SHEET_HTML_URL.format(sheet_id=gs.sheet_id)
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            resp = await client.get(html_url)
            resp.raise_for_status()
            html = resp.text
    except Exception as exc:
        logger.warning("Google Sheet fetch failed: %s. Using cached data.", exc)
        return list(cache.values())

    # --- Parse HTML table ---
    parser = _TableParser()
    parser.feed(html)

    if not parser.rows:
        logger.warning("Google Sheet: no table rows found in HTML export.")
        return list(cache.values())

    # Find the column index for link_column (case-insensitive match)
    header_row = parser.rows[0]
    link_col_idx = None
    for i, cell in enumerate(header_row):
        if cell["text"].strip().lower() == gs.link_column.strip().lower():
            link_col_idx = i
            break

    if link_col_idx is None:
        logger.warning(
            "Google Sheet: column %r not found. Available: %s",
            gs.link_column,
            [c["text"] for c in header_row],
        )
        return list(cache.values())

    # Extract arXiv IDs from that column
    arxiv_ids: list[str] = []
    for row in parser.rows[1:]:  # skip header
        if link_col_idx >= len(row):
            continue
        cell = row[link_col_idx]
        arxiv_id = _extract_arxiv_id(cell["href"]) or _extract_arxiv_id(cell["text"])
        if arxiv_id and arxiv_id not in arxiv_ids:
            arxiv_ids.append(arxiv_id)

    logger.info("Google Sheet: found %d arXiv IDs", len(arxiv_ids))

    # --- Fetch abstracts for new IDs ---
    new_ids = [aid for aid in arxiv_ids if aid not in cache]
    for arxiv_id in new_ids:
        result = await _fetch_arxiv_abstract(arxiv_id)
        if result:
            cache[arxiv_id] = {
                "title": result["title"],
                "abstract": result["abstract"],
                "arxiv_id": arxiv_id,
                "fetched_at": str(date.today()),
            }

    # --- Save cache ---
    try:
        cache_path.write_text(json.dumps(cache, indent=2))
    except Exception as exc:
        logger.warning("Failed to save Google Sheet cache: %s", exc)

    # Return entries matching the IDs found in the sheet (preserve order)
    return [cache[aid] for aid in arxiv_ids if aid in cache]


def load_cached_liked_papers(config: "AppConfig") -> list[dict]:
    """Synchronous version — returns cached data only, no network call."""
    gs = config.sources.google_sheet
    if not gs.enabled or not gs.sheet_id:
        return []
    cache_path = Path(gs.cache_file)
    if not cache_path.exists():
        return []
    try:
        cache = json.loads(cache_path.read_text())
        return list(cache.values())
    except Exception:
        return []
