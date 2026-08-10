"""Orchestration: fetch → score → diff against history → notify."""

from __future__ import annotations

import logging
from pathlib import Path

from .config import Config
from .digest import Digest, render_html, render_json, render_text
from .matching import process
from .models import Listing
from .notify.email_smtp import EmailError, send_email
from .query import build_queries
from .sources import build_source, SourceError
from .store import Store

log = logging.getLogger(__name__)


def collect(config: Config) -> tuple[list[Listing], list[Listing], list[tuple[str, str]], dict]:
    """Run every enabled source.

    Returns (real_listings, search_links, errors, fetched_counts). Search links
    are separated out because they are navigation aids, not listings, and must
    skip scoring and de-duplication.
    """
    queries = build_queries(config.search)
    log.info("built %d queries", len(queries))

    listings: list[Listing] = []
    links: list[Listing] = []
    errors: list[tuple[str, str]] = []
    counts: dict[str, int] = {}

    for source_config in config.sources:
        if not source_config.enabled:
            log.info("skipping disabled source %s", source_config.name)
            continue
        try:
            source = build_source(config, source_config)
        except SourceError as exc:
            errors.append((source_config.name, str(exc)))
            continue

        try:
            fetched = source.fetch(queries)
        except SourceError as exc:
            log.warning("%s: %s", source_config.name, exc)
            errors.append((source_config.name, str(exc)))
            continue
        except Exception as exc:  # a broken adapter must not kill the run
            log.exception("%s: unexpected failure", source_config.name)
            errors.append((source_config.name, f"unexpected error: {exc}"))
            continue
        finally:
            source.close()

        real = [l for l in fetched if not l.raw.get("is_link")]
        link_items = [l for l in fetched if l.raw.get("is_link")]
        listings.extend(real)
        links.extend(link_items)
        counts[source_config.name] = len(real) or len(link_items)
        log.info("%s: %d listings, %d links", source_config.name, len(real), len(link_items))

    return listings, links, errors, counts


def run(config: Config, dry_run: bool = False) -> Digest:
    """Full daily run. With ``dry_run`` nothing is persisted or emailed."""
    raw_listings, links, errors, counts = collect(config)
    scored, drop_reasons = process(raw_listings, config.search)
    log.info("%d listings survived filtering", len(scored))

    digest = Digest(
        search_links=links,
        errors=errors,
        drop_reasons=drop_reasons,
        fetched_counts=counts,
    )

    if dry_run:
        # Nothing has been seen before, so everything is "new".
        digest.new_listings = scored
        return digest

    with Store(config.db_path) as store:
        new_listings, price_drops = store.partition(
            scored, config.price_drop_min_pct if config.track_price_drops else 10**9
        )
        digest.new_listings = new_listings
        digest.price_drops = price_drops if config.track_price_drops else []

        for listing in scored:
            store.upsert(listing, mark_reported=True)
        for source, count in counts.items():
            store.record_run(source, count, len(scored), len(new_listings))
        for source, err in errors:
            store.record_run(source, 0, 0, 0, error=err)

    _deliver(config, digest)
    return digest


def _deliver(config: Config, digest: Digest) -> None:
    notify = config.notify

    if notify.html_path:
        path = Path(notify.html_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_html(digest), encoding="utf-8")
        log.info("wrote %s", path)

    if notify.json_path:
        path = Path(notify.json_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_json(digest), encoding="utf-8")
        log.info("wrote %s", path)

    email_cfg = notify.email or {}
    if not email_cfg.get("enabled"):
        return
    if notify.skip_empty and not digest.has_content:
        log.info("nothing new; skipping email")
        return

    recipients = email_cfg.get("to") or []
    if isinstance(recipients, str):
        recipients = [recipients]

    try:
        send_email(
            host=email_cfg.get("smtp_host", ""),
            port=int(email_cfg.get("smtp_port", 587)),
            username=email_cfg.get("username", ""),
            password=email_cfg.get("password", ""),
            sender=email_cfg.get("from", email_cfg.get("username", "")),
            recipients=recipients,
            subject=digest.subject,
            text_body=render_text(digest),
            html_body=render_html(digest),
            use_tls=bool(email_cfg.get("use_tls", True)),
        )
    except EmailError as exc:
        log.error("email delivery failed: %s", exc)
        digest.errors.append(("email", str(exc)))
