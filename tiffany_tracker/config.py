"""Configuration loading and defaults."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

_ENV_RE = re.compile(r"\$\{([A-Z0-9_]+)\}")


def _expand_env(value: Any) -> Any:
    """Recursively expand ${VAR} references so secrets stay out of the YAML."""
    if isinstance(value, str):
        return _ENV_RE.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    return value


@dataclass
class SearchConfig:
    """What counts as a hit."""

    min_price: float = 0.0
    max_price: float = 5000.0
    # Listings scoring below this are dropped. 0-100.
    min_score: float = 45.0
    # Listings at or above this authenticity-risk score are flagged, not dropped,
    # unless drop_high_risk is set.
    risk_threshold: float = 60.0
    drop_high_risk: bool = False
    require_earring_term: bool = True
    require_brand_term: bool = True
    # Only alert on these collections; empty means all.
    collections: list[str] = field(default_factory=list)
    exclude_collections: list[str] = field(default_factory=list)
    materials: list[str] = field(default_factory=list)
    backings: list[str] = field(default_factory=list)
    exclude_terms: list[str] = field(default_factory=list)
    include_damaged: bool = False
    include_single_earring: bool = False
    # Override the built-in resale priors, keyed by collection key.
    resale_bands: dict[str, list[int]] = field(default_factory=dict)
    # A listing priced this fraction below the low end of its band is a "deal".
    deal_threshold: float = 0.75
    # Priced below this fraction of the band low is suspiciously cheap.
    too_cheap_ratio: float = 0.25


@dataclass
class SourceConfig:
    name: str
    enabled: bool = True
    options: dict = field(default_factory=dict)


@dataclass
class NotifyConfig:
    console: bool = True
    html_path: str | None = "out/digest.html"
    json_path: str | None = "out/listings.json"
    email: dict = field(default_factory=dict)
    # Only send an email when there is something new.
    skip_empty: bool = True


@dataclass
class Config:
    search: SearchConfig = field(default_factory=SearchConfig)
    sources: list[SourceConfig] = field(default_factory=list)
    notify: NotifyConfig = field(default_factory=NotifyConfig)
    db_path: str = "data/listings.db"
    # Report price drops on listings already seen, not just brand-new ones.
    track_price_drops: bool = True
    price_drop_min_pct: float = 5.0
    user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
    request_delay_seconds: float = 2.0
    max_listings_per_source: int = 120

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(
                f"Config not found: {path}. Copy config.example.yaml to {path} to start."
            )
        data = _expand_env(yaml.safe_load(path.read_text()) or {})
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict) -> "Config":
        cfg = cls()
        if "search" in data:
            known = {f for f in SearchConfig.__dataclass_fields__}
            cfg.search = SearchConfig(
                **{k: v for k, v in (data["search"] or {}).items() if k in known}
            )
        if "notify" in data:
            known = {f for f in NotifyConfig.__dataclass_fields__}
            cfg.notify = NotifyConfig(
                **{k: v for k, v in (data["notify"] or {}).items() if k in known}
            )
        for name, opts in (data.get("sources") or {}).items():
            opts = opts or {}
            cfg.sources.append(
                SourceConfig(
                    name=name,
                    enabled=bool(opts.get("enabled", True)),
                    options={k: v for k, v in opts.items() if k != "enabled"},
                )
            )
        for key in (
            "db_path",
            "track_price_drops",
            "price_drop_min_pct",
            "user_agent",
            "request_delay_seconds",
            "max_listings_per_source",
        ):
            if key in data and data[key] is not None:
                setattr(cfg, key, data[key])
        return cfg

    def source(self, name: str) -> SourceConfig | None:
        for s in self.sources:
            if s.name == name:
                return s
        return None
