"""Source registry."""

from __future__ import annotations

from ..config import Config, SourceConfig
from .base import Source, SourceError
from .craigslist import CraigslistSource
from .ebay import EbaySource
from .facebook import FacebookSource

REGISTRY: dict[str, type[Source]] = {
    CraigslistSource.name: CraigslistSource,
    EbaySource.name: EbaySource,
    FacebookSource.name: FacebookSource,
}


def build_source(config: Config, source_config: SourceConfig) -> Source:
    cls = REGISTRY.get(source_config.name)
    if cls is None:
        raise SourceError(
            f"unknown source {source_config.name!r}. Known: {', '.join(sorted(REGISTRY))}"
        )
    return cls(config, source_config)


__all__ = ["REGISTRY", "build_source", "Source", "SourceError"]
