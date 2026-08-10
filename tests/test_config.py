"""Config loading, env expansion, and query building."""

from __future__ import annotations

import pytest

from tiffany_tracker.config import Config, SearchConfig
from tiffany_tracker.query import build_queries


SAMPLE = """
search:
  min_price: 50
  max_price: 900
  collections: [hardwear]
  exclude_terms: [wholesale]
sources:
  craigslist:
    enabled: true
    regions: [sfbay, losangeles]
  ebay:
    enabled: false
    client_id: ${TEST_EBAY_ID}
    client_secret: ${TEST_EBAY_SECRET}
notify:
  console: false
  email:
    enabled: true
    password: ${TEST_SMTP_PASSWORD}
    to: [a@example.com]
db_path: "custom/path.db"
price_drop_min_pct: 12
"""


@pytest.fixture()
def config_file(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(SAMPLE)
    return path


def test_load_parses_all_sections(config_file):
    cfg = Config.load(config_file)
    assert cfg.search.min_price == 50
    assert cfg.search.max_price == 900
    assert cfg.search.collections == ["hardwear"]
    assert cfg.db_path == "custom/path.db"
    assert cfg.price_drop_min_pct == 12
    assert cfg.notify.console is False


def test_sources_parsed_with_enabled_flags(config_file):
    cfg = Config.load(config_file)
    assert {s.name for s in cfg.sources} == {"craigslist", "ebay"}
    assert cfg.source("craigslist").enabled is True
    assert cfg.source("ebay").enabled is False
    assert cfg.source("craigslist").options["regions"] == ["sfbay", "losangeles"]
    # `enabled` must not leak into options.
    assert "enabled" not in cfg.source("craigslist").options


def test_env_vars_are_expanded(config_file, monkeypatch):
    monkeypatch.setenv("TEST_EBAY_ID", "my-app-id")
    monkeypatch.setenv("TEST_EBAY_SECRET", "my-secret")
    monkeypatch.setenv("TEST_SMTP_PASSWORD", "hunter2")

    cfg = Config.load(config_file)
    assert cfg.source("ebay").options["client_id"] == "my-app-id"
    assert cfg.source("ebay").options["client_secret"] == "my-secret"
    assert cfg.notify.email["password"] == "hunter2"


def test_unset_env_var_becomes_empty_not_literal(config_file, monkeypatch):
    """An unset secret must not silently become the literal string '${VAR}'.

    Empty is what lets the adapters raise a clear 'credentials missing' error
    instead of sending a nonsense token and getting an opaque 401.
    """
    monkeypatch.delenv("TEST_EBAY_ID", raising=False)
    cfg = Config.load(config_file)
    assert cfg.source("ebay").options["client_id"] == ""


def test_missing_file_raises_with_guidance(tmp_path):
    with pytest.raises(FileNotFoundError, match="config.example.yaml"):
        Config.load(tmp_path / "nope.yaml")


def test_unknown_keys_are_ignored(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("search:\n  min_price: 10\n  wat: 5\n")
    assert Config.load(path).search.min_price == 10


def test_defaults_apply_to_empty_config(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("{}\n")
    cfg = Config.load(path)
    assert cfg.sources == []
    assert cfg.search.min_score == 45.0
    assert cfg.track_price_drops is True


# ---------------------------------------------------------------------------
# Query building
# ---------------------------------------------------------------------------


def test_queries_are_deduped():
    queries = build_queries(SearchConfig())
    assert len(queries) == len(set(queries))


def test_queries_never_double_the_brand_word():
    """'tiffany Tiffany Knot earrings' matches nothing on a literal search."""
    for q in build_queries(SearchConfig()):
        assert q.lower().count("tiffany") <= 1, q


def test_narrowing_puts_collection_queries_first():
    queries = build_queries(SearchConfig(collections=["hardwear"]))
    assert "hardwear" in queries[0].lower()
    # Broad sweeps still present as a safety net.
    assert "tiffany earrings" in queries


def test_excluded_collections_are_not_queried():
    queries = build_queries(SearchConfig(exclude_collections=["schlumberger"]))
    assert not any("schlumberger" in q.lower() for q in queries)


def test_material_and_backing_filters_add_queries():
    queries = build_queries(SearchConfig(materials=["gold_18k"], backings=["hoop"]))
    assert any("18k" in q for q in queries)
    assert any("hoop" in q for q in queries)


def test_limit_is_respected():
    assert len(build_queries(SearchConfig(), limit=5)) == 5
