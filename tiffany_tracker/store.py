"""SQLite persistence.

Two jobs:
  1. Remember which listings we have already reported, so the daily digest only
     contains genuinely new items.
  2. Keep a price history per listing, so we can alert on price drops — often
     more actionable than new listings, since a piece that has sat unsold for
     three weeks is exactly the one whose seller will negotiate.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .models import Listing, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    fingerprint   TEXT PRIMARY KEY,
    source        TEXT NOT NULL,
    source_id     TEXT NOT NULL,
    title         TEXT NOT NULL,
    url           TEXT NOT NULL,
    price         REAL,
    currency      TEXT,
    location      TEXT,
    image_url     TEXT,
    seller        TEXT,
    score         REAL,
    risk          REAL,
    collections   TEXT,
    first_seen    TEXT NOT NULL,
    last_seen     TEXT NOT NULL,
    reported_at   TEXT
);

CREATE TABLE IF NOT EXISTS price_history (
    fingerprint TEXT NOT NULL,
    price       REAL,
    seen_at     TEXT NOT NULL,
    PRIMARY KEY (fingerprint, seen_at)
);

CREATE TABLE IF NOT EXISTS runs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    source     TEXT,
    fetched    INTEGER,
    kept       INTEGER,
    new_count  INTEGER,
    error      TEXT
);

CREATE INDEX IF NOT EXISTS idx_listings_last_seen ON listings(last_seen);
CREATE INDEX IF NOT EXISTS idx_price_history_fp ON price_history(fingerprint);
"""


@dataclass
class PriceDrop:
    listing: Listing
    old_price: float
    new_price: float

    @property
    def pct(self) -> float:
        if not self.old_price:
            return 0.0
        return (self.old_price - self.new_price) / self.old_price * 100.0


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def known_fingerprints(self) -> set[str]:
        rows = self.conn.execute("SELECT fingerprint FROM listings").fetchall()
        return {r["fingerprint"] for r in rows}

    def last_price(self, fingerprint: str) -> float | None:
        row = self.conn.execute(
            "SELECT price FROM listings WHERE fingerprint = ?", (fingerprint,)
        ).fetchone()
        return row["price"] if row and row["price"] is not None else None

    def upsert(self, listing: Listing, mark_reported: bool = False) -> bool:
        """Insert or update. Returns True if this fingerprint was not seen before."""
        now = utcnow().isoformat()
        fp = listing.fingerprint
        existing = self.conn.execute(
            "SELECT fingerprint FROM listings WHERE fingerprint = ?", (fp,)
        ).fetchone()
        is_new = existing is None

        if is_new:
            self.conn.execute(
                """INSERT INTO listings (fingerprint, source, source_id, title, url, price,
                       currency, location, image_url, seller, score, risk, collections,
                       first_seen, last_seen, reported_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    fp,
                    listing.source,
                    listing.source_id,
                    listing.title,
                    listing.url,
                    listing.price,
                    listing.currency,
                    listing.location,
                    listing.image_url,
                    listing.seller,
                    listing.score,
                    listing.risk,
                    ",".join(listing.collections),
                    now,
                    now,
                    now if mark_reported else None,
                ),
            )
        else:
            self.conn.execute(
                """UPDATE listings
                      SET title=?, url=?, price=?, location=?, image_url=?, seller=?,
                          score=?, risk=?, collections=?, last_seen=?,
                          reported_at=COALESCE(reported_at, ?)
                    WHERE fingerprint=?""",
                (
                    listing.title,
                    listing.url,
                    listing.price,
                    listing.location,
                    listing.image_url,
                    listing.seller,
                    listing.score,
                    listing.risk,
                    ",".join(listing.collections),
                    now,
                    now if mark_reported else None,
                    fp,
                ),
            )

        if listing.price is not None:
            self.conn.execute(
                "INSERT OR REPLACE INTO price_history (fingerprint, price, seen_at) VALUES (?,?,?)",
                (fp, listing.price, now),
            )
        self.conn.commit()
        return is_new

    def partition(
        self, listings: list[Listing], min_drop_pct: float
    ) -> tuple[list[Listing], list[PriceDrop]]:
        """Split a scored batch into brand-new listings and price drops.

        Must be called before ``upsert``, since it compares against stored prices.
        """
        known = self.known_fingerprints()
        new: list[Listing] = []
        drops: list[PriceDrop] = []

        for listing in listings:
            fp = listing.fingerprint
            if fp not in known:
                new.append(listing)
                continue
            previous = self.last_price(fp)
            if previous is not None and listing.price is not None and listing.price < previous:
                pct = (previous - listing.price) / previous * 100.0
                if pct >= min_drop_pct:
                    drops.append(PriceDrop(listing, previous, listing.price))
        return new, drops

    def record_run(
        self,
        source: str,
        fetched: int,
        kept: int,
        new_count: int,
        error: str | None = None,
    ) -> None:
        self.conn.execute(
            """INSERT INTO runs (started_at, source, fetched, kept, new_count, error)
               VALUES (?,?,?,?,?,?)""",
            (utcnow().isoformat(), source, fetched, kept, new_count, error),
        )
        self.conn.commit()

    def stats(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) c FROM listings").fetchone()["c"]
        by_source = self.conn.execute(
            "SELECT source, COUNT(*) c FROM listings GROUP BY source ORDER BY c DESC"
        ).fetchall()
        return {"total": total, "by_source": {r["source"]: r["c"] for r in by_source}}
