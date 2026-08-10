"""Facebook Marketplace adapter.

READ THIS BEFORE ENABLING.

Meta shut off third-party access to Marketplace years ago. There is no public
API, no RSS, no partner feed. That leaves exactly three ways to get Marketplace
data, and this adapter implements all three so the trade-off is yours to make:

``mode: link``  (default, recommended starting point)
    Generates ready-to-click, fully-parameterized Marketplace search URLs and
    puts them in the daily digest. Nothing is automated, nothing is scraped, no
    account risk whatsoever. You click three links over morning coffee and
    Facebook itself does the filtering — sorted newest-first, radius and price
    already applied. This is genuinely most of the value for near-zero cost.

``mode: apify``
    Delegates collection to a third-party scraping provider via their API. They
    operate the infrastructure and carry the compliance burden. Costs money
    (roughly cents per run) and needs an APIFY_TOKEN. No risk to your own
    Facebook account, since your account is never used.

``mode: playwright``
    Drives a real Chromium browser using a persistent profile that YOU log into
    once, by hand. Fully automatic, entirely free, and the option with real
    downsides:

      * It is against Facebook's Terms of Service. Automated collection of
        Marketplace data is not permitted regardless of intent.
      * The account doing it can be rate-limited, checkpointed, or disabled.
        Use a throwaway account, never the account you actually care about.
      * Facebook's DOM is obfuscated and changes without notice, so the
        selectors here will eventually break and need updating.

    This adapter deliberately does NOT implement proxy rotation, fingerprint
    spoofing, or CAPTCHA solving. It runs once a day at human pace. If it gets
    blocked, the answer is to switch to ``link`` or ``apify`` mode, not to
    escalate.

Default is ``link`` on purpose.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import urlencode

import requests

from ..models import Listing, parse_price
from .base import Source, SourceError

log = logging.getLogger(__name__)

MARKETPLACE_BASE = "https://www.facebook.com/marketplace"
ITEM_HREF_RE = re.compile(r"/marketplace/item/(\d+)")

# Facebook's own sort keys.
SORT_NEWEST = "creation_time_descend"


def build_search_url(
    query: str,
    city: str = "",
    radius_km: int | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    days_since_listed: int | None = None,
    sort: str = SORT_NEWEST,
) -> str:
    """Build a deep-linked Marketplace search URL.

    Every filter Facebook's UI exposes is available as a query parameter, which
    is what makes ``link`` mode worth having: the URL encodes the entire search,
    so the click lands on exactly the filtered, newest-first result set.
    """
    params: dict[str, str] = {"query": query, "sortBy": sort, "exact": "false"}
    if radius_km is not None:
        params["radius"] = str(radius_km)
    if min_price is not None:
        params["minPrice"] = str(int(min_price))
    if max_price is not None:
        params["maxPrice"] = str(int(max_price))
    if days_since_listed is not None:
        params["daysSinceListed"] = str(days_since_listed)

    path = f"{MARKETPLACE_BASE}/{city}/search" if city else f"{MARKETPLACE_BASE}/search"
    return f"{path}?{urlencode(params)}"


class FacebookSource(Source):
    name = "facebook"
    zero_config = True  # in link mode

    # -- link mode ---------------------------------------------------------

    def _link_mode(self, queries: list[str]) -> list[Listing]:
        """Emit one pseudo-listing per search URL, for the digest to render.

        These carry ``raw['is_link']`` so the renderer shows them as a "search
        these yourself" block rather than pretending they are real listings.
        """
        city = self.options.get("city", "")
        radius = self.options.get("radius_km")
        days = self.options.get("days_since_listed", 1)
        max_queries = int(self.options.get("max_queries", 8))

        out: list[Listing] = []
        for query in queries[:max_queries]:
            url = build_search_url(
                query=query,
                city=city,
                radius_km=radius,
                min_price=self.config.search.min_price or None,
                max_price=self.config.search.max_price or None,
                days_since_listed=days,
            )
            out.append(
                Listing(
                    source=self.name,
                    source_id=f"link:{query}",
                    title=query,
                    url=url,
                    description="Facebook Marketplace saved search",
                    raw={"is_link": True},
                )
            )
        return out

    # -- apify mode --------------------------------------------------------

    def _apify_mode(self, queries: list[str]) -> list[Listing]:
        token = self.options.get("apify_token")
        actor = self.options.get("apify_actor", "apify~facebook-marketplace-scraper")
        if not token:
            raise SourceError("facebook: mode=apify requires apify_token (set APIFY_TOKEN).")

        max_queries = int(self.options.get("max_queries", 4))
        city = self.options.get("city", "")
        results: list[Listing] = []

        for query in queries[:max_queries]:
            payload = {
                "query": query,
                "maxItems": int(self.options.get("limit_per_query", 40)),
            }
            if city:
                payload["location"] = city
            if self.config.search.max_price:
                payload["maxPrice"] = int(self.config.search.max_price)

            url = f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"
            try:
                resp = self.session.post(
                    url, params={"token": token}, json=payload, timeout=180
                )
                resp.raise_for_status()
            except requests.RequestException as exc:
                log.warning("facebook/apify: query %r failed: %s", query, exc)
                self.polite_sleep()
                continue

            for item in resp.json() or []:
                listing = self._from_apify_item(item)
                if listing:
                    results.append(listing)
            self.polite_sleep()

        return results[: self.config.max_listings_per_source]

    def _from_apify_item(self, item: dict) -> Listing | None:
        """Normalize a provider payload.

        Field names vary between actors, so probe the common spellings rather
        than hard-coding one provider's schema.
        """
        item_id = item.get("id") or item.get("itemId") or item.get("listingId")
        title = item.get("title") or item.get("marketplace_listing_title") or item.get("name")
        url = item.get("url") or item.get("listingUrl") or item.get("link")
        if not (item_id and title):
            return None
        if not url:
            url = f"{MARKETPLACE_BASE}/item/{item_id}"

        price = parse_price(
            item.get("price")
            or item.get("listing_price")
            or (item.get("listingPrice") or {}).get("amount")
        )
        location = item.get("location") or item.get("locationText")
        if isinstance(location, dict):
            location = location.get("text") or location.get("name")

        return Listing(
            source=self.name,
            source_id=str(item_id),
            title=str(title),
            url=str(url),
            price=price,
            location=location,
            image_url=item.get("image") or item.get("imageUrl") or item.get("primaryPhotoUrl"),
            description=str(item.get("description") or ""),
            seller=item.get("sellerName"),
            raw=item,
        )

    # -- playwright mode ---------------------------------------------------

    def _playwright_mode(self, queries: list[str]) -> list[Listing]:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise SourceError(
                "facebook: mode=playwright needs Playwright. "
                "Run: pip install playwright && playwright install chromium"
            ) from exc

        profile_dir = self.options.get("profile_dir")
        if not profile_dir:
            raise SourceError(
                "facebook: mode=playwright requires profile_dir — a browser profile "
                "you have logged into Facebook with once, by hand. "
                "See README 'Facebook Marketplace' for the one-time setup."
            )

        city = self.options.get("city", "")
        radius = self.options.get("radius_km")
        days = self.options.get("days_since_listed", 1)
        max_queries = int(self.options.get("max_queries", 4))
        headless = bool(self.options.get("headless", True))
        scrolls = int(self.options.get("scrolls", 3))

        results: list[Listing] = []
        seen: set[str] = set()

        with sync_playwright() as pw:
            context = pw.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                headless=headless,
                user_agent=self.config.user_agent,
                viewport={"width": 1400, "height": 1000},
            )
            try:
                page = context.new_page()
                for query in queries[:max_queries]:
                    url = build_search_url(
                        query=query,
                        city=city,
                        radius_km=radius,
                        min_price=self.config.search.min_price or None,
                        max_price=self.config.search.max_price or None,
                        days_since_listed=days,
                    )
                    try:
                        page.goto(url, timeout=45000, wait_until="domcontentloaded")
                        page.wait_for_timeout(3500)
                    except Exception as exc:
                        log.warning("facebook/playwright: %r failed to load: %s", query, exc)
                        continue

                    if "login" in page.url or "checkpoint" in page.url:
                        raise SourceError(
                            "facebook: the browser profile is not logged in (redirected to "
                            f"{page.url}). Log in by hand once with headless: false, then retry."
                        )

                    for _ in range(scrolls):
                        page.mouse.wheel(0, 4000)
                        page.wait_for_timeout(1800)

                    for card in self._extract_cards(page):
                        if card.source_id in seen:
                            continue
                        seen.add(card.source_id)
                        results.append(card)

                    self.polite_sleep()
                    if len(results) >= self.config.max_listings_per_source:
                        break
            finally:
                context.close()

        return results[: self.config.max_listings_per_source]

    def _extract_cards(self, page) -> list[Listing]:
        """Pull listing cards out of a rendered results page.

        Facebook's class names are generated and rotate constantly, so anchoring
        on them is hopeless. Anchoring on the item URL shape is far more durable:
        every result card is wrapped in an <a href="/marketplace/item/<id>">.
        Text is then read from the card's own innerText and parsed positionally,
        because the inner elements carry no stable attributes either.
        """
        script = """
        () => {
          const out = [];
          const anchors = document.querySelectorAll('a[href*="/marketplace/item/"]');
          for (const a of anchors) {
            const m = a.getAttribute('href').match(/\\/marketplace\\/item\\/(\\d+)/);
            if (!m) continue;
            const card = a.closest('div[class]') || a;
            const img = card.querySelector('img');
            out.push({
              id: m[1],
              href: a.href.split('?')[0],
              text: (card.innerText || '').trim(),
              image: img ? img.src : null,
            });
          }
          return out;
        }
        """
        try:
            raw_cards = page.evaluate(script)
        except Exception as exc:
            log.warning("facebook/playwright: card extraction failed: %s", exc)
            return []

        listings: list[Listing] = []
        for card in raw_cards:
            lines = [ln.strip() for ln in (card.get("text") or "").split("\n") if ln.strip()]
            if not lines:
                continue

            # Card text is typically: price, title, location. Price is whichever
            # line leads with a currency symbol; title is the longest remaining
            # line, which beats positional indexing when Facebook inserts badges
            # like "Just listed" or "Free shipping".
            price = None
            price_idx = None
            for i, line in enumerate(lines):
                if re.match(r"^\s*[$£€]", line):
                    price = parse_price(line)
                    price_idx = i
                    break

            candidates = [ln for i, ln in enumerate(lines) if i != price_idx]
            if not candidates:
                continue
            title = max(candidates, key=len)
            location = candidates[-1] if len(candidates) > 1 and candidates[-1] != title else None

            listings.append(
                Listing(
                    source=self.name,
                    source_id=card["id"],
                    title=title,
                    url=card["href"],
                    price=price,
                    location=location,
                    image_url=card.get("image"),
                    description=" ".join(lines),
                )
            )
        return listings

    # -- dispatch ----------------------------------------------------------

    def fetch(self, queries: list[str]) -> list[Listing]:
        mode = (self.options.get("mode") or "link").lower()
        if mode == "link":
            return self._link_mode(queries)
        if mode == "apify":
            return self._apify_mode(queries)
        if mode == "playwright":
            return self._playwright_mode(queries)
        raise SourceError(f"facebook: unknown mode {mode!r} (use link, apify or playwright)")
