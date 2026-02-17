from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class PaperData:
    dedup_key: str
    title: str
    url: str
    source: str
    abstract: Optional[str] = None
    authors: list[str] = field(default_factory=list)
    pdf_url: Optional[str] = None
    source_id: Optional[str] = None
    categories: list[str] = field(default_factory=list)
    published_date: Optional[str] = None
    score: Optional[float] = None


class BaseFetcher(ABC):
    @abstractmethod
    async def fetch(self) -> list[PaperData]:
        ...
