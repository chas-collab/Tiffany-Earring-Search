"""Query expansion.

A single "tiffany earrings" search is the main reason people miss listings.
Sellers title things "T&Co open heart studs 925" with no "Tiffany" anywhere, or
"Elsa Peretti bean earring" with no brand at all. Marketplace search is literal,
so the fix is to issue many narrow queries instead of one broad one.

This module turns the config into a deduped, prioritized query list.
"""

from __future__ import annotations

from .config import SearchConfig
from . import taxonomy

# Broad sweeps that catch listings with no collection named.
BASE_QUERIES: tuple[str, ...] = (
    "tiffany earrings",
    "tiffany & co earrings",
    "tiffany co earrings",
    "t&co earrings",
    "tiffany studs",
    "tiffany hoops",
    "tiffany sterling earrings",
    "tiffany 925 earrings",
    "tiffany 18k earrings",
    "authentic tiffany earrings",
    "vintage tiffany earrings",
    "tiffany earrings with box",
)

# Sellers who do not write "Tiffany" but do name the designer.
DESIGNER_QUERIES: dict[str, str] = {
    "Elsa Peretti": "elsa peretti earrings",
    "Paloma Picasso": "paloma picasso earrings",
    "Jean Schlumberger": "jean schlumberger earrings",
}


def _active_designers(cfg: SearchConfig) -> list[str]:
    """Designers still worth searching for given the user's collection filters.

    A designer sweep is dropped only when every one of that designer's
    collections has been excluded — otherwise excluding one Peretti line would
    silently stop us searching for all the others.
    """
    excluded = set(cfg.exclude_collections)
    allowed = set(cfg.collections) if cfg.collections else None

    active = []
    for designer in DESIGNER_QUERIES:
        keys = [c.key for c in taxonomy.COLLECTIONS if c.designer == designer]
        live = [
            k for k in keys if k not in excluded and (allowed is None or k in allowed)
        ]
        if live:
            active.append(designer)
    return active


def build_queries(cfg: SearchConfig, limit: int | None = None) -> list[str]:
    """Return an ordered, deduped query list.

    Ordering is deliberate: collection-specific queries first when the user has
    narrowed to particular lines, because those are the highest-precision
    searches and per-source result caps will bite the tail of the list.
    """
    queries: list[str] = []

    def add(q: str) -> None:
        q = " ".join(q.split()).strip()
        if q and q not in queries:
            queries.append(q)

    targets = cfg.collections or [c.key for c in taxonomy.COLLECTIONS]
    narrowed = bool(cfg.collections)

    def brand_qualified(term: str) -> str:
        """Prefix with 'tiffany' unless the term already carries the brand.

        Several collection names ("Tiffany Knot", "Tiffany HardWear") already
        start with the brand, and "tiffany Tiffany Knot earrings" matches
        nothing on a literal search engine.
        """
        return term if "tiffany" in term.lower() else f"tiffany {term}"

    collection_queries: list[str] = []
    for key in targets:
        coll = taxonomy.COLLECTIONS_BY_KEY.get(key)
        if not coll or key in cfg.exclude_collections:
            continue
        # The collection name alone, plus brand-qualified, plus earring-qualified.
        collection_queries.append(f"{brand_qualified(coll.display)} earrings")
        if narrowed:
            collection_queries.append(f"{coll.display} earrings")
            # A couple of the most natural aliases, not all of them — query
            # budgets are finite and aliases have diminishing returns.
            for alias in coll.aliases[:2]:
                collection_queries.append(brand_qualified(alias))

    if narrowed:
        for q in collection_queries:
            add(q)
        for q in BASE_QUERIES:
            add(q)
    else:
        for q in BASE_QUERIES:
            add(q)
        for designer in _active_designers(cfg):
            add(DESIGNER_QUERIES[designer])
        for q in collection_queries:
            add(q)

    # Material-qualified sweeps when the user cares about a specific metal.
    for material in cfg.materials:
        terms = taxonomy.MATERIALS.get(material, ())
        if terms:
            add(f"tiffany {terms[0]} earrings")

    # Style-qualified sweeps.
    for backing in cfg.backings:
        terms = taxonomy.BACKINGS.get(backing, ())
        if terms:
            add(f"tiffany {terms[0]} earrings")

    if limit:
        return queries[:limit]
    return queries
