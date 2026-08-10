"""Command line entry point."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import Config
from .digest import render_text
from .matching import score_listing
from .models import Listing
from .query import build_queries
from .runner import run
from .sources.facebook import build_search_url
from .store import Store
from . import taxonomy


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def cmd_run(args: argparse.Namespace) -> int:
    config = Config.load(args.config)
    digest = run(config, dry_run=args.dry_run)
    if config.notify.console or args.dry_run:
        print(render_text(digest))
    return 0


def cmd_queries(args: argparse.Namespace) -> int:
    config = Config.load(args.config)
    queries = build_queries(config.search)
    print(f"{len(queries)} queries:\n")
    for i, q in enumerate(queries, 1):
        print(f"{i:>3}. {q}")
    return 0


def cmd_links(args: argparse.Namespace) -> int:
    """Print Facebook Marketplace search URLs without running anything."""
    config = Config.load(args.config)
    fb = config.source("facebook")
    opts = fb.options if fb else {}
    queries = build_queries(config.search, limit=args.limit)

    print("Facebook Marketplace searches (newest-first, filters applied):\n")
    for q in queries:
        url = build_search_url(
            query=q,
            city=opts.get("city", ""),
            radius_km=opts.get("radius_km"),
            min_price=config.search.min_price or None,
            max_price=config.search.max_price or None,
            days_since_listed=opts.get("days_since_listed", 1),
        )
        print(f"• {q}\n  {url}\n")
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    """Score an ad-hoc title so you can tune thresholds against real examples."""
    config = Config.load(args.config)
    listing = Listing(
        source="manual",
        source_id="test",
        title=args.title,
        url="https://example.com",
        price=args.price,
        description=args.description or "",
    )
    score_listing(listing, config.search)

    print(f"\nTitle:   {listing.title}")
    if listing.price:
        print(f"Price:   {listing.price_display}")
    print(f"\nConfidence : {listing.score:.0f}/100")
    print(f"Risk       : {listing.risk:.0f}/100")
    if listing.deal is not None:
        print(f"Vs resale  : {listing.deal:.0%} of band low")
    if listing.collections:
        names = [taxonomy.COLLECTIONS_BY_KEY[k].display for k in listing.collections]
        print(f"Collection : {', '.join(names)}")
    if listing.reasons:
        print("\nPositive signals:")
        for r in listing.reasons:
            print(f"  + {r}")
    if listing.flags:
        print("\nWarnings:")
        for f in listing.flags:
            print(f"  ! {f}")

    from .matching import passes_filters

    ok, why = passes_filters(listing, config.search)
    print(f"\nWould alert: {'YES' if ok else 'NO'}" + ("" if ok else f"  ({why})"))
    return 0


def cmd_collections(args: argparse.Namespace) -> int:
    print(f"{len(taxonomy.COLLECTIONS)} known Tiffany earring collections:\n")
    print(f"  {'key':<32} {'name':<36} typical resale")
    print(f"  {'-'*32} {'-'*36} --------------")
    for c in taxonomy.COLLECTIONS:
        band = f"${c.resale_band[0]:,}-${c.resale_band[1]:,}" if c.resale_band else "—"
        print(f"  {c.key:<32} {c.display:<36} {band}")
    print("\nUse the key column in config.yaml under search.collections.")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    config = Config.load(args.config)
    if not Path(config.db_path).exists():
        print(f"No database yet at {config.db_path}. Run a scan first.")
        return 0
    with Store(config.db_path) as store:
        stats = store.stats()
    print(f"Listings tracked: {stats['total']}")
    for source, count in stats["by_source"].items():
        print(f"  {source:<14} {count}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tiffany-tracker",
        description="Daily watch for Tiffany & Co. earrings across resale marketplaces.",
    )
    parser.add_argument("-c", "--config", default="config.yaml", help="config file path")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run a full scan and send the digest")
    p_run.add_argument(
        "--dry-run",
        action="store_true",
        help="fetch and score but write nothing and send nothing",
    )
    p_run.set_defaults(func=cmd_run)

    sub.add_parser("queries", help="show the expanded search queries").set_defaults(
        func=cmd_queries
    )

    p_links = sub.add_parser("links", help="print Facebook Marketplace search URLs")
    p_links.add_argument("--limit", type=int, default=10)
    p_links.set_defaults(func=cmd_links)

    p_test = sub.add_parser("test", help="score a title to tune your filters")
    p_test.add_argument("title")
    p_test.add_argument("--price", type=float)
    p_test.add_argument("--description", default="")
    p_test.set_defaults(func=cmd_test)

    sub.add_parser("collections", help="list known collections").set_defaults(
        func=cmd_collections
    )
    sub.add_parser("stats", help="show tracking database stats").set_defaults(func=cmd_stats)

    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    try:
        return args.func(args)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
