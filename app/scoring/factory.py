from __future__ import annotations

from typing import TYPE_CHECKING

from .base import BaseEmbedder

if TYPE_CHECKING:
    from ..config import AppConfig

_embedder_cache: dict[str, BaseEmbedder] = {}


def get_embedder(config: "AppConfig") -> BaseEmbedder:
    """Return (and cache) the embedder selected in config."""
    embedder_type = config.scoring.embedder.lower()
    cache_key = f"{embedder_type}:{config.scoring.local_model}:{config.scoring.voyage_model}"

    if cache_key not in _embedder_cache:
        if embedder_type == "local":
            from .local_embedder import LocalEmbedder
            _embedder_cache[cache_key] = LocalEmbedder(config.scoring.local_model)
        elif embedder_type == "voyage":
            api_key = config.scoring.voyage_api_key
            if not api_key:
                raise ValueError(
                    "Voyage embedder selected but no API key set. "
                    "Add voyage_api_key in config.yaml or set RSS_VOYAGE_API_KEY."
                )
            from .voyage_embedder import VoyageEmbedder
            _embedder_cache[cache_key] = VoyageEmbedder(api_key, config.scoring.voyage_model)
        else:
            raise ValueError(f"Unknown embedder type: {embedder_type!r}. Use 'local' or 'voyage'.")

    return _embedder_cache[cache_key]
