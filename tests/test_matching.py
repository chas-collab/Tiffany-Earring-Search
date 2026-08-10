"""Tests for the taxonomy and scoring engine.

These are the tests that matter: the whole system's usefulness is whether it
tells real Tiffany earrings apart from the noise, and that logic is fully
offline and deterministic.
"""

from __future__ import annotations

import pytest

from tiffany_tracker.config import SearchConfig
from tiffany_tracker.matching import passes_filters, process, score_listing
from tiffany_tracker.models import Listing, parse_price
from tiffany_tracker import taxonomy


def make(title: str, price: float | None = 200, description: str = "", src="test") -> Listing:
    return Listing(
        source=src,
        source_id=title[:24],
        title=title,
        url="https://example.com/x",
        price=price,
        description=description,
    )


def scored(title: str, price: float | None = 200, description: str = "", cfg=None) -> Listing:
    return score_listing(make(title, price, description), cfg or SearchConfig())


# ---------------------------------------------------------------------------
# Price parsing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("$1,250.00", 1250.0),
        ("US $340", 340.0),
        ("250", 250.0),
        ("$89.99", 89.99),
        ("Free", None),
        ("", None),
        (None, None),
        ("Contact for price", None),
        (0, None),
        (445.5, 445.5),
    ],
)
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------


def test_normalize_strips_decoration():
    assert taxonomy.normalize("✨TIFFANY & Co.✨ Open-Heart Earrings!!!") == (
        "tiffany & co. open heart earrings"
    )


def test_contains_any_respects_word_boundaries():
    text = taxonomy.normalize("gorgeous earrings from czech republic")
    # "cz" must not fire inside "czech"
    assert taxonomy.contains_any(text, ("cz",)) == []
    # "ring" must not fire inside "earrings"
    assert taxonomy.contains_any(text, ("ring",)) == []


# ---------------------------------------------------------------------------
# The listings we want
# ---------------------------------------------------------------------------


def test_genuine_listing_scores_high():
    l = scored(
        "Tiffany & Co. Elsa Peretti Open Heart Earrings Sterling Silver 925",
        price=180,
        description="Authentic, stamped T&CO 925, comes with original blue box and pouch.",
    )
    assert l.score >= 80
    assert l.risk < 40
    assert "peretti_open_heart" in l.collections


def test_hallmark_and_provenance_reduce_risk():
    bare = scored("Tiffany & Co earrings sterling silver", price=200)
    documented = scored(
        "Tiffany & Co earrings sterling silver",
        price=200,
        description="Stamped T&CO 925, original receipt and blue box included.",
    )
    assert documented.risk < bare.risk
    assert documented.score > bare.score


def test_collection_detection_handles_misspellings():
    assert "hardwear" in scored("Tiffany Hardware ball earrings").collections
    assert "peretti_open_heart" in scored("Elsa Perretti open heart studs").collections
    assert "schlumberger" in scored("Tiffany Shlumberger earrings").collections


def test_multiple_collections_detected():
    l = scored("Tiffany Return to Tiffany heart tag and Elsa Peretti bean earrings")
    assert "return_to_tiffany" in l.collections
    assert "peretti_bean" in l.collections


# ---------------------------------------------------------------------------
# The noise we want gone
# ---------------------------------------------------------------------------


def test_inspired_by_is_flagged_as_counterfeit():
    l = scored("Tiffany inspired open heart earrings sterling silver", price=25)
    assert l.risk >= 60
    assert any("counterfeit" in f for f in l.flags)


def test_tiffany_style_lamp_is_rejected():
    l = scored("Tiffany style stained glass table lamp", price=120)
    ok, why = passes_filters(l, SearchConfig())
    assert not ok


def test_tiffany_blue_costume_jewellery_is_penalised():
    plain = scored("Tiffany blue crystal drop earrings", price=15)
    real = scored("Tiffany & Co. sterling silver earrings", price=150)
    assert plain.score < real.score


def test_necklace_is_rejected_when_no_earring_term():
    l = scored("Tiffany & Co Return to Tiffany heart tag necklace", price=200)
    ok, why = passes_filters(l, SearchConfig())
    assert not ok
    assert "earring" in why


def test_earring_term_rescues_soft_category_words():
    # "ring" appears via "earrings"; must not be treated as wrong-category.
    l = scored("Tiffany & Co Atlas earrings", price=300)
    assert not l.flags or not any("wrong category" in f for f in l.flags)


def test_empty_box_listing_is_rejected():
    l = scored("Tiffany & Co empty blue box only earrings size", price=20)
    assert any("wrong category" in f for f in l.flags)


def test_single_earring_excluded_by_default():
    l = scored("Tiffany & Co single earring open heart replacement", price=60)
    ok, why = passes_filters(l, SearchConfig())
    assert not ok
    assert "single" in why


def test_damaged_excluded_by_default():
    l = scored("Tiffany & Co earrings broken missing backing", price=40)
    ok, why = passes_filters(l, SearchConfig())
    assert not ok


# ---------------------------------------------------------------------------
# Price reasoning
# ---------------------------------------------------------------------------


def test_absurdly_cheap_schlumberger_is_high_risk():
    l = scored("Tiffany Schlumberger sixteen stone earrings", price=45)
    assert l.risk >= 60
    assert any("below resale" in f for f in l.flags)


def test_under_market_listing_is_boosted_and_marked():
    cfg = SearchConfig()
    l = score_listing(
        make("Tiffany & Co Elsa Peretti Open Heart earrings sterling", price=55), cfg
    )
    # Band low for open heart is 80; 55/80 = 0.69, under the 0.75 deal threshold
    # but above the 0.25 too-cheap ratio.
    assert l.deal is not None and l.deal < cfg.deal_threshold
    assert any("under market" in r for r in l.reasons)


def test_resale_band_override_is_honoured():
    cfg = SearchConfig(resale_bands={"peretti_open_heart": [1000, 2000]})
    l = score_listing(make("Tiffany Elsa Peretti Open Heart earrings", price=200), cfg)
    # 200 vs a band low of 1000 is now 20%, i.e. suspiciously cheap.
    assert l.risk >= 40


def test_missing_price_is_flagged_not_fatal():
    l = scored("Tiffany & Co Open Heart earrings sterling silver", price=None)
    assert "no price listed" in l.flags


# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------


def test_price_bounds_enforced():
    cfg = SearchConfig(min_price=100, max_price=500)
    cheap = score_listing(make("Tiffany & Co earrings sterling", price=50), cfg)
    dear = score_listing(make("Tiffany & Co earrings sterling", price=900), cfg)
    assert not passes_filters(cheap, cfg)[0]
    assert not passes_filters(dear, cfg)[0]


def test_collection_allowlist():
    cfg = SearchConfig(collections=["hardwear"])
    on = score_listing(make("Tiffany HardWear ball earrings", price=400), cfg)
    off = score_listing(make("Tiffany Atlas earrings", price=400), cfg)
    assert passes_filters(on, cfg)[0]
    assert not passes_filters(off, cfg)[0]


def test_material_allowlist():
    cfg = SearchConfig(materials=["gold_18k"])
    gold = score_listing(make("Tiffany & Co 18k gold earrings", price=900), cfg)
    silver = score_listing(make("Tiffany & Co sterling silver earrings", price=150), cfg)
    assert passes_filters(gold, cfg)[0]
    assert not passes_filters(silver, cfg)[0]


def test_user_exclude_terms():
    cfg = SearchConfig(exclude_terms=["wholesale"])
    l = score_listing(make("Tiffany & Co earrings wholesale lot", price=300), cfg)
    assert not passes_filters(l, cfg)[0]


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def test_process_dedups_crossposts_and_ranks_deals_first():
    cfg = SearchConfig()
    a = make("Tiffany & Co Elsa Peretti Open Heart Earrings Silver", price=60, src="ebay")
    b = make("Tiffany & Co Elsa Peretti Open Heart Earrings Silver", price=60, src="craigslist")
    c = make("Tiffany & Co HardWear ball earrings 18k gold", price=1100, src="ebay")

    kept, drops = process([a, b, c], cfg)
    titles = [l.title for l in kept]
    assert len(titles) == 2, f"crosspost not collapsed: {titles}"
    assert drops.get("crosspost duplicate") == 1
    # The under-market open heart should rank ahead of the at-market HardWear.
    assert "Open Heart" in kept[0].title


def test_process_reports_drop_reasons():
    cfg = SearchConfig()
    kept, drops = process(
        [
            make("Tiffany style stained glass lamp", price=100),
            make("random bicycle for sale", price=100),
            make("Tiffany & Co Open Heart earrings sterling", price=200),
        ],
        cfg,
    )
    assert len(kept) == 1
    assert sum(drops.values()) == 2
