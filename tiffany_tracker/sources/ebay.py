"""eBay adapter, via the official Browse API.

eBay is the highest-signal source available through a sanctioned, stable API.
It needs a free developer key (App ID + Cert ID), which is a five-minute signup
at developer.ebay.com. In exchange you get structured prices, conditions, seller
feedback and item locations — no HTML parsing, no breakage when eBay reskins.

Auth is OAuth2 client-credentials; the token is cached for its lifetime.
"""

from __future__ import annotations

import base64
import logging
import time
from datetime import datetime
from urllib.parse import quote

import requests

from ..models import Listing, parse_price
from .base import Source, SourceError

log = logging.getLogger(__name__)

OAUTH_URL = "https://api.ebay.com/identity/v1/oauth2/token"
BROWSE_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
SCOPE = "https://api.ebay.com/oauth/api_scope"

# Jewelry & Watches > Fashion Jewelry > Earrings and Fine Jewelry > Fine Earrings.
DEFAULT_CATEGORY_IDS = "50647,10985"


class EbaySource(Source):
    name = "ebay"
    zero_config = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._token: str | None = None
        self._token_expires: float = 0.0

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_expires - 60:
            return self._token

        client_id = self.options.get("client_id")
        client_secret = self.options.get("client_secret")
        if not client_id or not client_secret:
            raise SourceError(
                "ebay: client_id/client_secret missing. Set EBAY_CLIENT_ID and "
                "EBAY_CLIENT_SECRET, or disable the ebay source."
            )

        creds = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
        try:
            resp = self.session.post(
                OAUTH_URL,
                headers={
                    "Authorization": f"Basic {creds}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={"grant_type": "client_credentials", "scope": SCOPE},
                timeout=25,
            )
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise SourceError(f"ebay: token request failed: {exc}") from exc

        payload = resp.json()
        self._token = payload["access_token"]
        self._token_expires = time.time() + int(payload.get("expires_in", 7200))
        return self._token

    def _to_listing(self, item: dict) -> Listing | None:
        item_id = item.get("itemId")
        title = item.get("title")
        url = item.get("itemWebUrl")
        if not (item_id and title and url):
            return None

        price_block = item.get("price") or {}
        price = parse_price(price_block.get("value"))
        currency = price_block.get("currency", "USD")

        location = None
        loc = item.get("itemLocation") or {}
        if loc:
            location = ", ".join(
                p for p in (loc.get("city"), loc.get("stateOrProvince"), loc.get("country")) if p
            )

        posted_at = None
        created = item.get("itemCreationDate")
        if created:
            try:
                posted_at = datetime.fromisoformat(created.replace("Z", "+00:00"))
            except ValueError:
                pass

        # Roll structured eBay fields into the description so the taxonomy
        # scorer can see condition and item specifics, not just the title.
        extra = [item.get("condition") or ""]
        for aspect in item.get("localizedAspects") or []:
            extra.append(f"{aspect.get('name','')}: {aspect.get('value','')}")

        seller = (item.get("seller") or {}).get("username")

        return Listing(
            source=self.name,
            source_id=str(item_id),
            title=title,
            url=url,
            price=price,
            currency=currency,
            location=location,
            image_url=(item.get("image") or {}).get("imageUrl"),
            description=" ".join(e for e in extra if e),
            posted_at=posted_at,
            seller=seller,
            raw={"condition": item.get("condition")},
        )

    def fetch(self, queries: list[str]) -> list[Listing]:
        token = self._get_token()
        marketplace = self.options.get("marketplace_id", "EBAY_US")
        category_ids = self.options.get("category_ids", DEFAULT_CATEGORY_IDS)
        limit = int(self.options.get("limit_per_query", 50))
        max_queries = int(self.options.get("max_queries", 8))
        buying_options = self.options.get("buying_options")

        headers = {
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": marketplace,
            "Content-Type": "application/json",
        }
        if self.options.get("zip_code"):
            headers["X-EBAY-C-ENDUSERCTX"] = (
                f"contextualLocation=country%3DUS%2Czip%3D{self.options['zip_code']}"
            )

        results: list[Listing] = []
        seen: set[str] = set()
        attempts = 0
        failures = 0
        last_error = ""

        for query in queries[:max_queries]:
            attempts += 1
            params = {
                "q": query,
                "limit": str(limit),
                "sort": "newlyListed",
            }
            if category_ids:
                params["category_ids"] = str(category_ids)

            filters = []
            if self.config.search.max_price:
                filters.append(
                    f"price:[{self.config.search.min_price}..{self.config.search.max_price}]"
                )
                filters.append("priceCurrency:USD")
            if buying_options:
                filters.append(f"buyingOptions:{{{buying_options}}}")
            if filters:
                params["filter"] = ",".join(filters)

            try:
                resp = self.session.get(BROWSE_URL, headers=headers, params=params, timeout=30)
                resp.raise_for_status()
            except requests.RequestException as exc:
                log.warning("ebay: query %r failed: %s", query, exc)
                failures += 1
                last_error = str(exc)
                self.polite_sleep()
                continue

            for item in resp.json().get("itemSummaries") or []:
                listing = self._to_listing(item)
                if listing and listing.source_id not in seen:
                    seen.add(listing.source_id)
                    results.append(listing)

            self.polite_sleep()
            if len(results) >= self.config.max_listings_per_source:
                break

        # See the note in craigslist.py: total failure must not masquerade as a
        # quiet day.
        if attempts and failures == attempts:
            raise SourceError(f"all {attempts} queries failed (last error: {last_error})")

        return results[: self.config.max_listings_per_source]
