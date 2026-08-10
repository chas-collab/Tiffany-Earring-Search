"""Craigslist adapter, via the public per-search RSS feeds.

This is the zero-config source: no account, no API key, no browser. Craigslist
exposes any search as RSS by appending ``format=rss``, which is a documented,
intentionally public interface — so it is the safest source to lean on and the
right one to smoke-test the pipeline with.

Region coverage is explicit: Craigslist has no national search, so the adapter
fans out across whichever ``regions`` the config lists.
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import urlencode

import requests

from ..models import Listing, parse_price
from .base import Source, SourceError

log = logging.getLogger(__name__)

NS = {
    "rss": "http://purl.org/rss/1.0/",
    "dc": "http://purl.org/dc/elements/1.1/",
}

# Craigslist category codes. jwa = jewelry, sss = all for sale.
DEFAULT_CATEGORY = "jwa"


class CraigslistSource(Source):
    name = "craigslist"
    zero_config = True

    def _feed_url(self, region: str, query: str, category: str) -> str:
        params = {"query": query, "format": "rss", "sort": "date"}
        if self.options.get("max_price"):
            params["max_price"] = self.options["max_price"]
        if self.options.get("min_price"):
            params["min_price"] = self.options["min_price"]
        return f"https://{region}.craigslist.org/search/{category}?{urlencode(params)}"

    def _parse_feed(self, xml_text: str, region: str) -> list[Listing]:
        """Craigslist RSS is RDF, so items are top-level, not nested in <channel>."""
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as exc:
            log.warning("craigslist: could not parse feed for %s: %s", region, exc)
            return []

        listings: list[Listing] = []
        for item in root.findall(".//rss:item", NS) or root.findall(".//item"):
            def text(tag: str) -> str:
                for path in (f"rss:{tag}", tag):
                    el = item.find(path, NS) if ":" in path else item.find(path)
                    if el is not None and el.text:
                        return el.text.strip()
                return ""

            title = text("title")
            link = text("link")
            if not title or not link:
                continue

            description = text("description")
            posted_at = None
            date_el = item.find("dc:date", NS)
            if date_el is not None and date_el.text:
                try:
                    posted_at = datetime.fromisoformat(date_el.text.replace("Z", "+00:00"))
                except ValueError:
                    pass

            # Craigslist puts the price in the title as a trailing "- $250".
            price = None
            if " - $" in title:
                price = parse_price(title.rsplit(" - $", 1)[-1])
            if price is None:
                price = parse_price(description)

            listings.append(
                Listing(
                    source=self.name,
                    source_id=link.rstrip("/").rsplit("/", 1)[-1].replace(".html", ""),
                    title=title,
                    url=link,
                    price=price,
                    location=region,
                    description=description,
                    posted_at=posted_at,
                )
            )
        return listings

    def fetch(self, queries: list[str]) -> list[Listing]:
        regions = self.options.get("regions") or []
        if not regions:
            raise SourceError(
                "craigslist: no regions configured. Add e.g. regions: [sfbay, losangeles]"
            )
        category = self.options.get("category", DEFAULT_CATEGORY)
        max_queries = int(self.options.get("max_queries", 6))

        results: list[Listing] = []
        seen: set[str] = set()
        attempts = 0
        failures = 0
        last_error: str = ""

        for region in regions:
            for query in queries[:max_queries]:
                url = self._feed_url(region, query, category)
                attempts += 1
                try:
                    resp = self.session.get(url, timeout=25)
                    resp.raise_for_status()
                except requests.RequestException as exc:
                    log.warning("craigslist: %s/%s failed: %s", region, query, exc)
                    failures += 1
                    last_error = str(exc)
                    self.polite_sleep()
                    continue

                for listing in self._parse_feed(resp.text, region):
                    if listing.url in seen:
                        continue
                    seen.add(listing.url)
                    results.append(listing)

                self.polite_sleep()
                if len(results) >= self.config.max_listings_per_source:
                    return results[: self.config.max_listings_per_source]

        # A source that is entirely broken must say so. Returning an empty list
        # would render as "nothing new today", which is indistinguishable from a
        # genuinely quiet day — and a daily alert you cannot trust to be alive is
        # worse than no alert at all.
        if attempts and failures == attempts:
            raise SourceError(
                f"all {attempts} feed requests failed (last error: {last_error})"
            )

        return results
