"""Core data types shared by every source adapter."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone

from . import taxonomy

_PRICE_RE = re.compile(r"(\d[\d,]*)(?:\.(\d{1,2}))?")


def parse_price(raw: str | float | int | None) -> float | None:
    """Pull a numeric price out of whatever a marketplace hands back.

    Handles "$1,250.00", "US $340", "1 250 €", "Free", "Contact for price".
    Returns None when there is no usable number so callers can distinguish
    "unpriced" from "priced at zero".
    """
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw) if raw > 0 else None
    text = str(raw).strip().lower()
    if not text or text in {"free", "0", "contact", "contact for price", "make an offer"}:
        return None
    # Strip thousands separators that use spaces or non-breaking spaces.
    text = text.replace(" ", " ").replace(" ", "")
    match = _PRICE_RE.search(text)
    if not match:
        return None
    whole = match.group(1).replace(",", "")
    frac = match.group(2) or "0"
    try:
        value = float(f"{whole}.{frac}")
    except ValueError:
        return None
    return value if value > 0 else None


@dataclass
class Listing:
    """One marketplace listing, normalized across sources."""

    source: str
    source_id: str
    title: str
    url: str
    price: float | None = None
    currency: str = "USD"
    location: str | None = None
    image_url: str | None = None
    description: str = ""
    posted_at: datetime | None = None
    seller: str | None = None
    raw: dict = field(default_factory=dict)

    # Populated by the scorer.
    score: float = 0.0
    risk: float = 0.0
    deal: float | None = None
    reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    collections: list[str] = field(default_factory=list)

    @property
    def fingerprint(self) -> str:
        """Stable identity for dedup and 'have I seen this?' checks.

        Keyed on source + the source's own id, which is the only thing that
        survives a marketplace re-rendering its URLs with new tracking params.
        """
        return hashlib.sha256(f"{self.source}:{self.source_id}".encode()).hexdigest()[:32]

    @property
    def cross_source_key(self) -> str:
        """Loose key used to spot the same item crossposted to several sites.

        Normalized title words (sorted, deduped) plus rounded price. Sellers who
        list on both Marketplace and Mercari usually reuse the exact title.
        """
        words = sorted(set(taxonomy.normalize(self.title).split()))
        bucket = int(self.price // 10) if self.price else -1
        return hashlib.sha256(f"{' '.join(words)}:{bucket}".encode()).hexdigest()[:32]

    @property
    def price_display(self) -> str:
        if self.price is None:
            return "—"
        symbol = {"USD": "$", "EUR": "€", "GBP": "£"}.get(self.currency, f"{self.currency} ")
        return f"{symbol}{self.price:,.0f}"

    def to_row(self) -> dict:
        d = asdict(self)
        d.pop("raw", None)
        d["posted_at"] = self.posted_at.isoformat() if self.posted_at else None
        d["fingerprint"] = self.fingerprint
        return d


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
