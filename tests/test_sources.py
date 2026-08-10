"""Source adapter tests.

The network is never touched. Feed parsing runs against a captured payload, and
failure handling is driven by monkeypatched sessions.
"""

from __future__ import annotations

import pytest
import requests

from tiffany_tracker.config import Config, SourceConfig
from tiffany_tracker.sources import build_source
from tiffany_tracker.sources.base import SourceError
from tiffany_tracker.sources.craigslist import CraigslistSource
from tiffany_tracker.sources.facebook import FacebookSource, build_search_url

# A trimmed but structurally faithful Craigslist RSS (RDF) response.
SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns="http://purl.org/rss/1.0/"
         xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel><title>craigslist</title></channel>
<item rdf:about="https://sfbay.craigslist.org/sby/jwl/d/x/7712345678.html">
  <title>Tiffany &amp; Co Elsa Peretti Open Heart Earrings - $85</title>
  <link>https://sfbay.craigslist.org/sby/jwl/d/x/7712345678.html</link>
  <description>Authentic sterling silver, stamped T&amp;CO 925</description>
  <dc:date>2026-08-10T09:12:33-07:00</dc:date>
</item>
<item rdf:about="https://sfbay.craigslist.org/sby/jwl/d/y/7712345679.html">
  <title>Tiffany style stained glass lamp - $120</title>
  <link>https://sfbay.craigslist.org/sby/jwl/d/y/7712345679.html</link>
  <description>Lovely lamp</description>
  <dc:date>2026-08-10T08:00:00-07:00</dc:date>
</item>
</rdf:RDF>
"""


@pytest.fixture()
def config():
    cfg = Config()
    cfg.request_delay_seconds = 0
    return cfg


class FakeResponse:
    def __init__(self, text: str = "", status: int = 200):
        self.text = text
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


# ---------------------------------------------------------------------------
# Craigslist
# ---------------------------------------------------------------------------


def test_craigslist_parses_rss(config):
    src = CraigslistSource(config, SourceConfig("craigslist", options={"regions": ["sfbay"]}))
    listings = src._parse_feed(SAMPLE_RSS, "sfbay")

    assert len(listings) == 2
    first = listings[0]
    assert first.title == "Tiffany & Co Elsa Peretti Open Heart Earrings - $85"
    assert first.price == 85.0
    assert first.source_id == "7712345678"
    assert first.url.endswith("7712345678.html")
    assert first.location == "sfbay"
    assert first.posted_at is not None
    assert first.posted_at.year == 2026


def test_craigslist_handles_malformed_feed(config):
    src = CraigslistSource(config, SourceConfig("craigslist", options={"regions": ["sfbay"]}))
    assert src._parse_feed("this is not xml at all", "sfbay") == []


def test_craigslist_requires_regions(config):
    src = CraigslistSource(config, SourceConfig("craigslist", options={}))
    with pytest.raises(SourceError, match="no regions"):
        src.fetch(["tiffany earrings"])


def test_craigslist_raises_when_every_request_fails(config, monkeypatch):
    """Total failure must not look like a quiet day."""
    src = CraigslistSource(
        config, SourceConfig("craigslist", options={"regions": ["sfbay"], "max_queries": 2})
    )

    def boom(*args, **kwargs):
        raise requests.ConnectionError("network down")

    monkeypatch.setattr(src.session, "get", boom)
    with pytest.raises(SourceError, match="all 2 feed requests failed"):
        src.fetch(["tiffany earrings", "tiffany studs"])


def test_craigslist_partial_failure_still_returns_results(config, monkeypatch):
    src = CraigslistSource(
        config, SourceConfig("craigslist", options={"regions": ["sfbay"], "max_queries": 2})
    )
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise requests.ConnectionError("transient")
        return FakeResponse(SAMPLE_RSS)

    monkeypatch.setattr(src.session, "get", flaky)
    results = src.fetch(["tiffany earrings", "tiffany studs"])
    assert len(results) == 2


def test_craigslist_dedups_across_queries(config, monkeypatch):
    src = CraigslistSource(
        config, SourceConfig("craigslist", options={"regions": ["sfbay"], "max_queries": 3})
    )
    monkeypatch.setattr(src.session, "get", lambda *a, **k: FakeResponse(SAMPLE_RSS))
    # Same feed returned three times; identical URLs must collapse.
    assert len(src.fetch(["a", "b", "c"])) == 2


# ---------------------------------------------------------------------------
# Facebook
# ---------------------------------------------------------------------------


def test_facebook_link_mode_needs_no_network(config):
    src = FacebookSource(
        config, SourceConfig("facebook", options={"mode": "link", "city": "nyc"})
    )
    listings = src.fetch(["tiffany earrings", "t&co earrings"])
    assert len(listings) == 2
    assert all(l.raw.get("is_link") for l in listings)
    assert all("facebook.com/marketplace/nyc/search" in l.url for l in listings)


def test_facebook_link_mode_is_the_default(config):
    src = FacebookSource(config, SourceConfig("facebook", options={}))
    listings = src.fetch(["tiffany earrings"])
    assert listings and listings[0].raw.get("is_link")


def test_facebook_rejects_unknown_mode(config):
    src = FacebookSource(config, SourceConfig("facebook", options={"mode": "telepathy"}))
    with pytest.raises(SourceError, match="unknown mode"):
        src.fetch(["tiffany earrings"])


def test_facebook_playwright_mode_requires_profile_dir(config):
    pytest.importorskip("playwright")
    src = FacebookSource(config, SourceConfig("facebook", options={"mode": "playwright"}))
    with pytest.raises(SourceError, match="profile_dir"):
        src.fetch(["tiffany earrings"])


def test_facebook_apify_mode_requires_token(config):
    src = FacebookSource(config, SourceConfig("facebook", options={"mode": "apify"}))
    with pytest.raises(SourceError, match="apify_token"):
        src.fetch(["tiffany earrings"])


def test_search_url_encodes_filters():
    url = build_search_url(
        "t&co earrings", city="nyc", radius_km=65, min_price=40, max_price=1200,
        days_since_listed=1,
    )
    assert "/marketplace/nyc/search" in url
    assert "query=t%26co+earrings" in url          # ampersand must be encoded
    assert "sortBy=creation_time_descend" in url   # newest first
    assert "minPrice=40" in url and "maxPrice=1200" in url
    assert "radius=65" in url and "daysSinceListed=1" in url


def test_search_url_without_city_uses_global_search():
    assert "/marketplace/search" in build_search_url("tiffany earrings")


def test_apify_item_normalization_probes_field_spellings(config):
    src = FacebookSource(config, SourceConfig("facebook", options={"mode": "apify"}))
    listing = src._from_apify_item(
        {"listingId": "999", "marketplace_listing_title": "Tiffany earrings", "price": "$140"}
    )
    assert listing is not None
    assert listing.source_id == "999"
    assert listing.price == 140.0
    # No url supplied: one must be synthesised from the id.
    assert listing.url.endswith("/marketplace/item/999")


def test_apify_item_without_id_is_skipped(config):
    src = FacebookSource(config, SourceConfig("facebook", options={"mode": "apify"}))
    assert src._from_apify_item({"title": "no id here"}) is None


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def test_registry_builds_known_sources(config):
    for name in ("craigslist", "ebay", "facebook"):
        assert build_source(config, SourceConfig(name)) is not None


def test_registry_rejects_unknown_source(config):
    with pytest.raises(SourceError, match="unknown source"):
        build_source(config, SourceConfig("etsy"))
