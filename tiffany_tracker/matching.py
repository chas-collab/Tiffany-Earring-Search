"""Scoring and filtering.

Three independent numbers are produced per listing:

* ``score``  0-100  — how confident we are this is a real Tiffany earring listing
                      matching what the user asked for.
* ``risk``   0-100  — how likely it is counterfeit or misrepresented.
* ``deal``   ratio  — asking price divided by the low end of the expected resale
                      band. Below 1.0 is cheap; well below is either a find or a
                      warning, which is why it feeds ``risk`` too.

Keeping them separate matters: a listing can be obviously a genuine Tiffany
earring (high score) and still be priced like a fake (high risk).
"""

from __future__ import annotations

from .config import SearchConfig
from .models import Listing
from . import taxonomy


def _band_for(feats: taxonomy.TextFeatures, cfg: SearchConfig) -> tuple[int, int] | None:
    """Resale band, honouring user overrides before built-in priors."""
    overrides = []
    for key in feats.collections:
        band = cfg.resale_bands.get(key)
        if band and len(band) == 2:
            overrides.append((int(band[0]), int(band[1])))
    if overrides:
        return (min(b[0] for b in overrides), max(b[1] for b in overrides))
    return taxonomy.resale_band_for(feats.collections)


def score_listing(listing: Listing, cfg: SearchConfig) -> Listing:
    """Populate score/risk/deal/reasons/flags on a listing, in place."""
    feats = taxonomy.extract_features(listing.title, listing.description)
    listing.collections = list(feats.collections)

    score = 0.0
    risk = 0.0
    reasons: list[str] = []
    flags: list[str] = []

    # ---- Brand evidence -------------------------------------------------
    if feats.brand_hits:
        score += 30
        reasons.append(f"brand term: {feats.brand_hits[0]}")
    # A bare "tiffany" with a colour/lamp context is not the maison.
    if feats.ambiguity and not feats.collections and not feats.hallmarks:
        score -= 25
        flags.append(f"ambiguous brand use: {feats.ambiguity[0]}")

    # ---- Product category ----------------------------------------------
    if feats.earring_hits:
        score += 20
        reasons.append(f"earring term: {feats.earring_hits[0]}")
    if feats.wrong_category:
        score -= 40
        flags.append(f"wrong category: {', '.join(feats.wrong_category[:3])}")

    # ---- Collection identification --------------------------------------
    if feats.collections:
        names = [taxonomy.COLLECTIONS_BY_KEY[k].display for k in feats.collections]
        score += min(25, 12 + 6 * len(feats.collections))
        reasons.append(f"collection: {', '.join(names[:3])}")

    # ---- Material / construction detail ---------------------------------
    if feats.materials:
        score += 8
        reasons.append(f"material: {', '.join(feats.materials[:3])}")
    if feats.backings:
        score += 5
        reasons.append(f"style: {', '.join(feats.backings[:2])}")
    if feats.stones:
        score += 4
        reasons.append(f"stone: {', '.join(feats.stones[:2])}")

    # ---- Authenticity evidence ------------------------------------------
    if feats.hallmarks:
        score += 10
        risk -= 15
        reasons.append(f"hallmark mentioned: {feats.hallmarks[0]}")
    if feats.provenance:
        score += 8
        risk -= 12
        reasons.append(f"provenance: {', '.join(feats.provenance[:3])}")

    # ---- Counterfeit evidence -------------------------------------------
    if feats.counterfeit:
        risk += 70
        score -= 35
        flags.append(f"counterfeit language: {', '.join(feats.counterfeit[:3])}")
    if feats.simulants:
        # Tiffany does use some simulant-adjacent stones, so this is a nudge not a kill.
        risk += 25
        flags.append(f"simulant stone: {', '.join(feats.simulants[:2])}")
    if feats.brand_hits and not feats.hallmarks and not feats.provenance:
        risk += 10

    # ---- Condition -------------------------------------------------------
    if feats.condition:
        reasons.append(f"condition: {feats.condition}")
        if feats.condition == "damaged":
            flags.append("damaged or incomplete")
        elif feats.condition in {"new", "excellent"}:
            score += 4
    if feats.is_pair is False:
        flags.append("single earring, not a pair")

    # ---- Price sanity ----------------------------------------------------
    band = _band_for(feats, cfg)
    deal: float | None = None
    if band and listing.price:
        low, high = band
        deal = listing.price / low if low else None
        if deal is not None:
            if deal < cfg.too_cheap_ratio:
                # Graduated, not flat: a $45 Schlumberger (3% of band) is a far
                # louder alarm than a $200 piece from a $1,000 band (20%), and a
                # flat penalty scores those identically.
                depth = 1.0 - (deal / cfg.too_cheap_ratio) if cfg.too_cheap_ratio else 1.0
                risk += 30 + 40 * max(0.0, min(1.0, depth))
                flags.append(
                    f"priced far below resale band (${listing.price:,.0f} vs ${low:,}-${high:,})"
                )
            elif deal <= cfg.deal_threshold:
                score += 10
                reasons.append(
                    f"under market (${listing.price:,.0f} vs band ${low:,}-${high:,})"
                )
            elif listing.price > high * 1.5:
                flags.append(f"above typical resale (band ${low:,}-${high:,})")
    elif listing.price is None:
        flags.append("no price listed")

    listing.score = max(0.0, min(100.0, score))
    listing.risk = max(0.0, min(100.0, risk))
    listing.deal = deal
    listing.reasons = reasons
    listing.flags = flags
    return listing


def passes_filters(listing: Listing, cfg: SearchConfig) -> tuple[bool, str]:
    """Apply hard user filters. Returns (kept, reason_if_dropped)."""
    feats = taxonomy.extract_features(listing.title, listing.description)

    if cfg.require_brand_term and not feats.brand_hits:
        return False, "no brand term"
    if cfg.require_earring_term and not feats.earring_hits:
        return False, "no earring term"

    if listing.price is not None:
        if listing.price < cfg.min_price:
            return False, f"below min price ({listing.price:,.0f})"
        if listing.price > cfg.max_price:
            return False, f"above max price ({listing.price:,.0f})"

    if cfg.collections and not (set(feats.collections) & set(cfg.collections)):
        return False, "collection not in allowlist"
    if cfg.exclude_collections and (set(feats.collections) & set(cfg.exclude_collections)):
        return False, "collection excluded"
    if cfg.materials and not (set(feats.materials) & set(cfg.materials)):
        return False, "material not in allowlist"
    if cfg.backings and not (set(feats.backings) & set(cfg.backings)):
        return False, "style not in allowlist"

    if cfg.exclude_terms and taxonomy.contains_any(feats.text, tuple(cfg.exclude_terms)):
        return False, "matched user exclude term"

    if not cfg.include_damaged and feats.condition == "damaged":
        return False, "damaged"
    if not cfg.include_single_earring and feats.is_pair is False:
        return False, "single earring"

    if listing.score < cfg.min_score:
        return False, f"score {listing.score:.0f} below min {cfg.min_score:.0f}"
    if cfg.drop_high_risk and listing.risk >= cfg.risk_threshold:
        return False, f"risk {listing.risk:.0f} above threshold"

    return True, ""


def process(listings: list[Listing], cfg: SearchConfig) -> tuple[list[Listing], dict[str, int]]:
    """Score, filter, dedup and rank. Returns (kept, drop_reason_counts)."""
    drops: dict[str, int] = {}
    kept: list[Listing] = []

    for listing in listings:
        score_listing(listing, cfg)
        ok, why = passes_filters(listing, cfg)
        if ok:
            kept.append(listing)
        else:
            key = why.split("(")[0].strip()
            drops[key] = drops.get(key, 0) + 1

    # Collapse crossposts, keeping the highest-scoring copy.
    by_key: dict[str, Listing] = {}
    for listing in kept:
        existing = by_key.get(listing.cross_source_key)
        if existing is None or listing.score > existing.score:
            if existing is not None:
                listing.flags.append(f"also listed on {existing.source}")
            by_key[listing.cross_source_key] = listing
        else:
            existing.flags.append(f"also listed on {listing.source}")
    deduped = list(by_key.values())
    if len(deduped) < len(kept):
        drops["crosspost duplicate"] = len(kept) - len(deduped)

    # Best deals first, but high-risk listings sink regardless of how cheap they
    # are. Without this the ranking is actively counterproductive: the cheapest
    # thing in the digest is usually the most likely counterfeit, and putting it
    # at the top is exactly the wrong advice.
    deduped.sort(
        key=lambda x: (
            x.risk >= cfg.risk_threshold,
            x.deal if x.deal is not None else 99,
            -x.score,
        )
    )
    return deduped, drops
