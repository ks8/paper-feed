from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel


class ScheduleConfig(BaseModel):
    fetch_hour: int = 8
    fetch_minute: int = 0


class ArxivSourceConfig(BaseModel):
    enabled: bool = True
    categories: list[str] = ["cs.CV", "cs.LG", "cs.AI"]
    delay_between_requests_seconds: int = 3


class HuggingFaceSourceConfig(BaseModel):
    enabled: bool = True


class PapersWithCodeSourceConfig(BaseModel):
    enabled: bool = True
    max_pages: int = 2


class SourcesConfig(BaseModel):
    arxiv: ArxivSourceConfig = ArxivSourceConfig()
    huggingface: HuggingFaceSourceConfig = HuggingFaceSourceConfig()
    paperswithcode: PapersWithCodeSourceConfig = PapersWithCodeSourceConfig()


class EnrichmentConfig(BaseModel):
    claude_enabled: bool = False
    claude_api_key: str = ""
    claude_model: str = "claude-sonnet-4-5-20250929"
    enrich_top_n: int = 5


class ScoringConfig(BaseModel):
    embedder: str = "local"
    local_model: str = "all-MiniLM-L6-v2"
    voyage_api_key: str = ""
    voyage_model: str = "voyage-3"
    reranker_enabled: bool = False
    reranker_top_k: int = 50


class ProfileConfig(BaseModel):
    interests: str = ""
    liked_examples: list[str] = []


class UIConfig(BaseModel):
    default_min_score: float = 0.25
    papers_per_page: int = 50


class AppConfig(BaseModel):
    schedule: ScheduleConfig = ScheduleConfig()
    sources: SourcesConfig = SourcesConfig()
    enrichment: EnrichmentConfig = EnrichmentConfig()
    scoring: ScoringConfig = ScoringConfig()
    profile: ProfileConfig = ProfileConfig()
    ui: UIConfig = UIConfig()


def load_config(path: str | Path | None = None) -> AppConfig:
    if path is None:
        path = Path(__file__).parent.parent / "config.yaml"
    path = Path(path)
    if not path.exists():
        return AppConfig()
    with open(path) as f:
        raw = yaml.safe_load(f) or {}

    # Allow env var overrides for sensitive fields
    if "enrichment" in raw:
        raw["enrichment"].setdefault(
            "claude_api_key",
            os.environ.get("RSS_CLAUDE_API_KEY", ""),
        )
    if "scoring" in raw:
        raw["scoring"].setdefault(
            "voyage_api_key",
            os.environ.get("RSS_VOYAGE_API_KEY", ""),
        )

    return AppConfig.model_validate(raw)


def compute_profile_hash(config: AppConfig) -> str:
    """Hash of the profile + scoring config to detect when re-scoring is needed."""
    key = (
        config.scoring.embedder
        + config.scoring.local_model
        + config.scoring.voyage_model
        + config.profile.interests
        + "|".join(config.profile.liked_examples)
    )
    return hashlib.sha256(key.encode()).hexdigest()[:16]
