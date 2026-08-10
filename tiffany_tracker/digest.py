"""Digest rendering: plain text for the console, HTML for email."""

from __future__ import annotations

import html
import json
from dataclasses import dataclass, field
from datetime import datetime

from .models import Listing, utcnow
from .store import PriceDrop
from . import taxonomy


@dataclass
class Digest:
    new_listings: list[Listing] = field(default_factory=list)
    price_drops: list[PriceDrop] = field(default_factory=list)
    search_links: list[Listing] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)
    drop_reasons: dict[str, int] = field(default_factory=dict)
    fetched_counts: dict[str, int] = field(default_factory=dict)
    generated_at: datetime = field(default_factory=utcnow)

    @property
    def has_content(self) -> bool:
        return bool(self.new_listings or self.price_drops)

    @property
    def subject(self) -> str:
        n, d = len(self.new_listings), len(self.price_drops)
        if not n and not d:
            return "Tiffany earrings — nothing new today"
        bits = []
        if n:
            bits.append(f"{n} new listing{'s' if n != 1 else ''}")
        if d:
            bits.append(f"{d} price drop{'s' if d != 1 else ''}")
        best = min((l.deal for l in self.new_listings if l.deal is not None), default=None)
        tail = " — best is under market" if best is not None and best < 0.75 else ""
        return f"Tiffany earrings: {' and '.join(bits)}{tail}"


def _collection_names(listing: Listing) -> str:
    names = [
        taxonomy.COLLECTIONS_BY_KEY[k].display
        for k in listing.collections
        if k in taxonomy.COLLECTIONS_BY_KEY
    ]
    return ", ".join(names)


# --------------------------------------------------------------------------
# Text
# --------------------------------------------------------------------------


def render_text(digest: Digest) -> str:
    lines: list[str] = []
    stamp = digest.generated_at.strftime("%A %d %B %Y, %H:%M UTC")
    lines.append("=" * 72)
    lines.append(f"  TIFFANY EARRING WATCH — {stamp}")
    lines.append("=" * 72)
    lines.append("")

    if digest.new_listings:
        lines.append(f"NEW LISTINGS ({len(digest.new_listings)})")
        lines.append("-" * 72)
        for i, l in enumerate(digest.new_listings, 1):
            lines.append(f"{i}. {l.title}")
            meta = [l.price_display, l.source]
            if l.location:
                meta.append(l.location)
            lines.append(f"   {'  |  '.join(meta)}")
            coll = _collection_names(l)
            if coll:
                lines.append(f"   Collection: {coll}")
            # Only worth printing when it means something. On a wide band like
            # HardWear's $250-$1,800, "460% of band low" for an ordinary
            # at-market price is noise dressed up as a number.
            if l.deal is not None and l.deal <= 1.0:
                lines.append(f"   Price vs typical resale: {l.deal:.0%} of the low end")
            lines.append(f"   Confidence {l.score:.0f}/100   Risk {l.risk:.0f}/100")
            if l.flags:
                lines.append(f"   ⚠  {'; '.join(l.flags)}")
            lines.append(f"   {l.url}")
            lines.append("")
    else:
        lines.append("No new listings today.")
        lines.append("")

    if digest.price_drops:
        lines.append(f"PRICE DROPS ({len(digest.price_drops)})")
        lines.append("-" * 72)
        for d in digest.price_drops:
            lines.append(f"• {d.listing.title}")
            lines.append(
                f"   ${d.old_price:,.0f} → ${d.new_price:,.0f}  (down {d.pct:.0f}%)"
            )
            lines.append(f"   {d.listing.url}")
            lines.append("")

    if digest.search_links:
        lines.append("FACEBOOK MARKETPLACE — CLICK TO SEARCH")
        lines.append("-" * 72)
        lines.append("Marketplace has no API, so these are pre-filtered saved searches.")
        lines.append("Each link is already sorted newest-first with your price range applied.")
        lines.append("")
        for l in digest.search_links:
            lines.append(f"• {l.title}")
            lines.append(f"   {l.url}")
        lines.append("")

    if digest.errors:
        lines.append("SOURCE ERRORS")
        lines.append("-" * 72)
        for source, err in digest.errors:
            lines.append(f"• {source}: {err}")
        lines.append("")

    if digest.fetched_counts or digest.drop_reasons:
        lines.append("RUN SUMMARY")
        lines.append("-" * 72)
        for source, count in sorted(digest.fetched_counts.items()):
            lines.append(f"   fetched {count:>4} from {source}")
        for reason, count in sorted(digest.drop_reasons.items(), key=lambda x: -x[1]):
            lines.append(f"   filtered {count:>4}  ({reason})")
        lines.append("")

    return "\n".join(lines)


# --------------------------------------------------------------------------
# HTML
# --------------------------------------------------------------------------

_CSS = """
:root { color-scheme: light dark; }
body { margin:0; padding:24px; background:#f5f5f4; color:#1c1917;
       font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif; }
.wrap { max-width:720px; margin:0 auto; }
h1 { font-size:20px; margin:0 0 4px; letter-spacing:-0.01em; }
.stamp { color:#78716c; font-size:13px; margin-bottom:24px; }
h2 { font-size:13px; text-transform:uppercase; letter-spacing:.07em; color:#78716c;
     margin:28px 0 12px; padding-bottom:6px; border-bottom:1px solid #e7e5e4; }
.card { background:#fff; border:1px solid #e7e5e4; border-radius:10px; padding:14px 16px;
        margin-bottom:10px; }
.card a.title { color:#0c4a6e; font-weight:600; text-decoration:none; font-size:15px; }
.card a.title:hover { text-decoration:underline; }
.row { display:flex; gap:14px; align-items:flex-start; }
.thumb { width:76px; height:76px; object-fit:cover; border-radius:7px; flex-shrink:0;
         background:#f5f5f4; }
.price { font-size:19px; font-weight:700; margin:5px 0; }
.meta { color:#57534e; font-size:13px; }
.badge { display:inline-block; font-size:11px; padding:2px 8px; border-radius:99px;
         margin:5px 5px 0 0; font-weight:600; }
.deal  { background:#dcfce7; color:#14532d; }
.warn  { background:#fef3c7; color:#78350f; }
.risk  { background:#fee2e2; color:#7f1d1d; }
.info  { background:#e0f2fe; color:#075985; }
.drop  { color:#15803d; font-weight:600; }
.was   { color:#a8a29e; text-decoration:line-through; font-weight:400; }
.links a { display:block; padding:9px 0; color:#0c4a6e; text-decoration:none;
           border-bottom:1px solid #f5f5f4; font-size:14px; }
.note { color:#78716c; font-size:13px; margin-bottom:10px; }
.empty { background:#fff; border:1px dashed #d6d3d1; border-radius:10px; padding:28px;
         text-align:center; color:#78716c; }
.summary { color:#a8a29e; font-size:12px; margin-top:8px; }
@media (prefers-color-scheme: dark) {
  body { background:#1c1917; color:#e7e5e4; }
  .card,.empty { background:#292524; border-color:#44403c; }
  h2 { color:#a8a29e; border-color:#44403c; }
  .card a.title,.links a { color:#7dd3fc; }
  .meta { color:#a8a29e; }
  .links a { border-color:#44403c; }
}
"""


def _card_html(l: Listing) -> str:
    e = html.escape
    badges = []
    if l.deal is not None and l.deal <= 0.75:
        badges.append(f'<span class="badge deal">{l.deal:.0%} of typical resale</span>')
    if l.risk >= 60:
        badges.append(f'<span class="badge risk">authenticity risk {l.risk:.0f}</span>')
    coll = _collection_names(l)
    if coll:
        badges.append(f'<span class="badge info">{e(coll)}</span>')
    for flag in l.flags[:3]:
        badges.append(f'<span class="badge warn">{e(flag)}</span>')

    meta = [e(l.source)]
    if l.location:
        meta.append(e(l.location))
    meta.append(f"confidence {l.score:.0f}/100")

    thumb = (
        f'<img class="thumb" src="{e(l.image_url)}" alt="">' if l.image_url else ""
    )
    return f"""
    <div class="card"><div class="row">{thumb}<div style="flex:1">
      <a class="title" href="{e(l.url)}">{e(l.title)}</a>
      <div class="price">{e(l.price_display)}</div>
      <div class="meta">{' &middot; '.join(meta)}</div>
      <div>{''.join(badges)}</div>
    </div></div></div>"""


def render_html(digest: Digest) -> str:
    e = html.escape
    stamp = digest.generated_at.strftime("%A %d %B %Y, %H:%M UTC")
    parts = [
        "<!doctype html><html><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>{e(digest.subject)}</title><style>{_CSS}</style></head><body><div class='wrap'>",
        "<h1>Tiffany Earring Watch</h1>",
        f"<div class='stamp'>{e(stamp)}</div>",
    ]

    if digest.new_listings:
        parts.append(f"<h2>New listings ({len(digest.new_listings)})</h2>")
        parts.extend(_card_html(l) for l in digest.new_listings)
    else:
        parts.append("<h2>New listings</h2>")
        parts.append("<div class='empty'>Nothing new matched today.</div>")

    if digest.price_drops:
        parts.append(f"<h2>Price drops ({len(digest.price_drops)})</h2>")
        for d in digest.price_drops:
            parts.append(
                f"""<div class="card">
                <a class="title" href="{e(d.listing.url)}">{e(d.listing.title)}</a>
                <div class="price"><span class="was">${d.old_price:,.0f}</span>
                  &nbsp;<span class="drop">${d.new_price:,.0f} &darr; {d.pct:.0f}%</span></div>
                <div class="meta">{e(d.listing.source)}</div></div>"""
            )

    if digest.search_links:
        parts.append("<h2>Facebook Marketplace &mdash; click to search</h2>")
        parts.append(
            "<div class='note'>Marketplace has no API, so these are pre-filtered saved "
            "searches: already sorted newest-first with your price range and radius applied.</div>"
        )
        parts.append("<div class='card links'>")
        parts.extend(f"<a href='{e(l.url)}'>{e(l.title)}</a>" for l in digest.search_links)
        parts.append("</div>")

    if digest.errors:
        parts.append("<h2>Source errors</h2><div class='card'>")
        parts.extend(
            f"<div class='meta'><strong>{e(s)}</strong>: {e(msg)}</div>"
            for s, msg in digest.errors
        )
        parts.append("</div>")

    if digest.fetched_counts:
        summary = ", ".join(f"{v} from {k}" for k, v in sorted(digest.fetched_counts.items()))
        parts.append(f"<div class='summary'>Fetched {e(summary)}.</div>")

    parts.append("</div></body></html>")
    return "\n".join(parts)


def render_json(digest: Digest) -> str:
    return json.dumps(
        {
            "generated_at": digest.generated_at.isoformat(),
            "subject": digest.subject,
            "new_listings": [l.to_row() for l in digest.new_listings],
            "price_drops": [
                {
                    "listing": d.listing.to_row(),
                    "old_price": d.old_price,
                    "new_price": d.new_price,
                    "pct": round(d.pct, 1),
                }
                for d in digest.price_drops
            ],
            "search_links": [{"query": l.title, "url": l.url} for l in digest.search_links],
            "errors": [{"source": s, "error": m} for s, m in digest.errors],
            "fetched_counts": digest.fetched_counts,
            "drop_reasons": digest.drop_reasons,
        },
        indent=2,
        default=str,
    )
