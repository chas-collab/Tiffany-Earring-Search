"""Tests for persistence, new-vs-seen diffing, and digest rendering."""

from __future__ import annotations

import json

import pytest

from tiffany_tracker.config import SearchConfig
from tiffany_tracker.digest import Digest, render_html, render_json, render_text
from tiffany_tracker.matching import process
from tiffany_tracker.models import Listing
from tiffany_tracker.store import Store


def make(source_id: str, price: float | None, title: str | None = None) -> Listing:
    return Listing(
        source="ebay",
        source_id=source_id,
        title=title or "Tiffany & Co Elsa Peretti Open Heart Earrings Sterling Silver",
        url=f"https://example.com/{source_id}",
        price=price,
    )


@pytest.fixture()
def store(tmp_path):
    with Store(tmp_path / "t.db") as s:
        yield s


# ---------------------------------------------------------------------------
# New-vs-seen
# ---------------------------------------------------------------------------


def test_first_run_everything_is_new(store):
    batch = [make("a", 100), make("b", 200)]
    new, drops = store.partition(batch, 5.0)
    assert len(new) == 2
    assert drops == []


def test_second_run_nothing_is_new(store):
    batch = [make("a", 100), make("b", 200)]
    store.partition(batch, 5.0)
    for l in batch:
        store.upsert(l)

    new, drops = store.partition([make("a", 100), make("b", 200)], 5.0)
    assert new == []
    assert drops == []


def test_only_genuinely_new_listings_surface(store):
    store.upsert(make("a", 100))
    new, _ = store.partition([make("a", 100), make("c", 300)], 5.0)
    assert [l.source_id for l in new] == ["c"]


# ---------------------------------------------------------------------------
# Price drops
# ---------------------------------------------------------------------------


def test_price_drop_detected_above_threshold(store):
    store.upsert(make("a", 200))
    new, drops = store.partition([make("a", 150)], 5.0)
    assert new == []
    assert len(drops) == 1
    assert drops[0].old_price == 200
    assert drops[0].new_price == 150
    assert drops[0].pct == pytest.approx(25.0)


def test_small_drop_below_threshold_ignored(store):
    store.upsert(make("a", 200))
    _, drops = store.partition([make("a", 197)], 5.0)
    assert drops == []


def test_price_increase_is_not_a_drop(store):
    store.upsert(make("a", 200))
    _, drops = store.partition([make("a", 260)], 5.0)
    assert drops == []


def test_price_history_is_recorded(store):
    for price in (300, 250, 200):
        store.upsert(make("a", price))
    rows = store.conn.execute(
        "SELECT price FROM price_history WHERE fingerprint = ?",
        (make("a", 0).fingerprint,),
    ).fetchall()
    assert len(rows) >= 2


def test_fingerprint_is_stable_across_url_changes():
    a = make("a", 100)
    b = make("a", 100)
    b.url = "https://example.com/a?utm_source=whatever"
    assert a.fingerprint == b.fingerprint


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------


def test_stats_counts_by_source(store):
    store.upsert(make("a", 100))
    cl = make("b", 100)
    cl.source = "craigslist"
    store.upsert(cl)
    stats = store.stats()
    assert stats["total"] == 2
    assert stats["by_source"] == {"ebay": 1, "craigslist": 1}


# ---------------------------------------------------------------------------
# Digest rendering
# ---------------------------------------------------------------------------


def _sample_digest() -> Digest:
    kept, _ = process([make("a", 90), make("b", 1100, "Tiffany HardWear earrings 18k gold")],
                      SearchConfig())
    link = Listing(
        source="facebook",
        source_id="link:tiffany earrings",
        title="tiffany earrings",
        url="https://www.facebook.com/marketplace/search?query=tiffany+earrings",
        raw={"is_link": True},
    )
    return Digest(new_listings=kept, search_links=[link], fetched_counts={"ebay": 2})


def test_text_digest_contains_prices_and_links():
    out = render_text(_sample_digest())
    assert "TIFFANY EARRING WATCH" in out
    assert "$90" in out
    assert "https://example.com/a" in out
    assert "facebook.com/marketplace" in out


def test_html_digest_is_wellformed_and_escaped():
    digest = _sample_digest()
    digest.new_listings[0].title = 'Tiffany <script>alert("x")</script> earrings'
    out = render_html(digest)
    assert out.startswith("<!doctype html>")
    assert out.rstrip().endswith("</html>")
    assert "<script>alert" not in out
    assert "&lt;script&gt;" in out


def test_json_digest_is_parseable():
    payload = json.loads(render_json(_sample_digest()))
    assert payload["new_listings"]
    assert payload["search_links"][0]["query"] == "tiffany earrings"
    assert "generated_at" in payload


def test_subject_reflects_content():
    empty = Digest()
    assert "nothing new" in empty.subject.lower()

    digest = _sample_digest()
    assert "new listing" in digest.subject


def test_digest_has_content_ignores_search_links():
    """Search links alone must not trigger an email — they are the same every day."""
    link = Listing(
        source="facebook", source_id="l", title="q", url="https://x", raw={"is_link": True}
    )
    assert not Digest(search_links=[link]).has_content
