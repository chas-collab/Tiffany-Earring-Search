# Tiffany Earring Tracker

A daily watch for Tiffany & Co. earrings on resale marketplaces. Every morning it
tells you what is newly listed, what it costs, and gives you a link straight to
the listing — plus what got *cheaper* since yesterday.

```
NEW LISTINGS (2)
------------------------------------------------------------------------
1. Tiffany & Co Elsa Peretti Open Heart Earrings Sterling Silver 925
   $85  |  craigslist  |  sfbay
   Collection: Elsa Peretti Open Heart
   Price vs typical resale: 106% of the low end
   Confidence 94/100   Risk 0/100
   https://sfbay.craigslist.org/jwl/...

2. Tiffany Schlumberger Sixteen Stone Earrings Gold
   $42  |  ebay  |  Miami, FL
   Confidence 68/100   Risk 76/100
   ⚠  priced far below resale band ($42 vs $1,500-$20,000)
   https://ebay.com/itm/...
```

---

## Read this first: the Facebook problem

You asked specifically for Facebook Marketplace. Here is the honest situation,
because it shapes everything below.

**Marketplace has no public API.** Meta closed third-party access years ago —
there is no API, no RSS feed, no partner data feed. Unlike eBay, there is no
sanctioned way to ask Facebook "what's new today?" That is not a limitation of
this tool; it is a deliberate decision by Meta, and nothing can code around it.

That leaves three real options, and this tracker implements **all three** so the
trade-off is yours rather than mine:

| Mode | How it works | Cost | Risk | Automatic? |
|---|---|---|---|---|
| **`link`** *(default)* | Builds pre-filtered Marketplace search URLs and puts them in your digest | Free | None | No — you click |
| **`apify`** | A third-party scraping service collects the data via their API | ~cents per run | None to your account | Yes |
| **`playwright`** | A real browser drives a Facebook profile you logged into yourself | Free | **Against Facebook's ToS; the account can be restricted** | Yes |

**My recommendation: start on `link` mode**, which is the default. You get one
click per search, landing on Marketplace already filtered to your price range,
your radius, and sorted newest-first. It is most of the value for none of the
risk, and it never breaks.

If you want Facebook genuinely automated, **use `apify`**, not `playwright`.
Paying a few cents a day to a service that carries the compliance burden is a
much better trade than risking the Facebook account you and your girlfriend
actually use. `playwright` is included and it works, but be clear-eyed about it:
automated collection violates Facebook's Terms of Service, accounts doing it can
get rate-limited, checkpointed, or disabled, and Facebook's HTML changes without
notice so it will need occasional repair. If you use it, **use a throwaway
account.** It deliberately contains no proxy rotation, fingerprint spoofing or
CAPTCHA solving — if Facebook blocks it, the answer is to switch modes, not to
escalate.

**Meanwhile, eBay is the source that actually works.** It has a real, free,
sanctioned API, and it is where the overwhelming majority of secondhand Tiffany
actually trades. If you only set up one source, set up that one.

---

## Quick start (2 minutes, no accounts, no keys)

```bash
git clone <this repo> && cd Tiffany-Earring-Search
pip install -r requirements.txt && pip install -e .
cp config.example.yaml config.yaml
```

Open `config.yaml` and set two things:

```yaml
sources:
  facebook:
    city: "nyc"          # the slug in your Marketplace URL: facebook.com/marketplace/nyc/
  craigslist:
    regions: [sfbay]     # the subdomain: sfbay.craigslist.org
```

Then:

```bash
tiffany-tracker run
```

That runs Craigslist (no key needed) and prints your Facebook search links.
Open `out/digest.html` for the nicer version.

### Try it without waiting for a real scan

```bash
tiffany-tracker collections                       # the 32 collections it knows
tiffany-tracker queries                           # the 47 searches it will run
tiffany-tracker links                             # your Facebook Marketplace URLs
tiffany-tracker test "Tiffany inspired open heart earrings" --price 18
```

That last one is the tuning tool — paste in any listing title and see exactly how
it scores and whether it would have alerted you:

```
Confidence : 33/100
Risk       : 100/100
Warnings:
  ! counterfeit language: inspired
  ! priced far below resale band ($18 vs $80-$400)
Would alert: NO  (below min price)
```

---

## Adding eBay (5 minutes, free — do this one)

1. Sign up at [developer.ebay.com](https://developer.ebay.com/) and create an app.
2. Copy the **Production** App ID (client ID) and Cert ID (client secret).
3. Export them and flip `enabled: true` under `sources.ebay`:

```bash
export EBAY_CLIENT_ID=your-app-id
export EBAY_CLIENT_SECRET=your-cert-id
```

You now get structured prices, conditions, item specifics and seller info with no
HTML parsing and nothing that breaks when eBay reskins.

---

## Running it every day

### Option A — GitHub Actions (recommended, free)

`.github/workflows/daily.yml` is ready to go. Push the repo, then add your
secrets under **Settings → Secrets and variables → Actions**:

`EBAY_CLIENT_ID`, `EBAY_CLIENT_SECRET`, `SMTP_USERNAME`, `SMTP_PASSWORD`,
and `APIFY_TOKEN` if you use apify mode.

It runs at 13:00 UTC daily, emails the digest, and keeps the tracking database in
a rolling Actions cache so "new since yesterday" keeps working between runs.
Trigger a test run by hand from the Actions tab (**Run workflow**).

> Note: `config.yaml` needs to be committed for CI to see it. That is safe —
> every secret in it is a `${ENV_VAR}` reference, resolved at runtime from your
> CI secrets. **Never paste a real password into it.**

### Option B — cron on your own machine

```cron
0 9 * * * cd /path/to/Tiffany-Earring-Search && /usr/bin/tiffany-tracker run >> scan.log 2>&1
```

Use this one if you want `playwright` mode, since that needs a real browser and a
profile that stays logged in.

### Email delivery

```yaml
notify:
  email:
    enabled: true
    smtp_host: smtp.gmail.com
    smtp_port: 587
    username: ${SMTP_USERNAME}
    password: ${SMTP_PASSWORD}    # Gmail: an App Password, not your login password
    to: [you@example.com, your-partner@example.com]
```

`skip_empty: true` means no email on days when nothing new turns up, which is
most days — that is what keeps the alert worth opening.

---

## One-time setup for `playwright` mode

Only if you have read the risk section above and still want it.

```bash
pip install playwright && playwright install chromium
```

Set `headless: false` in `config.yaml`, run `tiffany-tracker run` once, and log
into Facebook by hand in the window that opens. The session persists in
`./fb-profile/` (gitignored). Set `headless: true` afterwards.

If a later run reports "the browser profile is not logged in", Facebook has
expired or challenged the session — repeat the manual login.

---

## What makes the search detailed

This is the part you asked me to push on. A plain "tiffany earrings" search is
the reason people miss listings *and* the reason they drown in junk. Six things
work against that:

**1. It knows 32 Tiffany earring collections.** Return to Tiffany, all the Elsa
Peretti lines (Open Heart, Bean, Teardrop, Diamonds by the Yard, Starfish…),
Paloma Picasso, HardWear, Tiffany T, Knot, Victoria, Soleste, Atlas, Schlumberger
and more — each with the misspellings sellers actually type. "Hardware" for
HardWear, "Elsa Perretti", "Shlumberger" all resolve correctly.

**2. It runs 47 searches, not one.** Sellers routinely write "T&Co open heart
studs 925" with no "Tiffany" anywhere, or "Elsa Peretti bean earring" with no
brand at all. Marketplace search is literal, so the fix is many narrow queries
instead of one broad one. `tiffany-tracker queries` shows them.

**3. It filters the noise that kills these searches.** Tiffany-*style* stained
glass lamps. "Tiffany blue" costume jewellery that has nothing to do with the
brand. Sellers named Tiffany. Necklaces and bracelets that matched on "Tiffany".
Empty blue boxes sold as collectibles. Each of those is a specific rule with a
test behind it.

**4. It scores counterfeit risk separately from relevance.** A listing can be
obviously a real Tiffany earring listing *and* be priced like a fake — those are
two different questions, so they get two different numbers. "Inspired by",
"dupe", "replica" and friends are caught outright. Beyond vocabulary, price is
the signal: a $42 "Schlumberger Sixteen Stone" is flagged loudly because genuine
ones do not trade at 3% of their resale band. Mentions of hallmarks ("stamped
T&CO 925") and provenance (blue box, receipt, papers) pull risk back down,
because they indicate a seller who physically examined the piece.

**5. It finds deals, not just listings.** Each collection carries a rough resale
band, so a piece priced well under its band is boosted and labelled. Risky
listings are pushed to the *bottom* regardless of price — the cheapest thing in
any given digest is usually the most likely counterfeit, and ranking it first
would be actively bad advice.

**6. It tracks price drops, not just new listings.** Often the more useful alert:
a piece that has sat unsold for three weeks is exactly the one whose seller will
negotiate. Anything already seen that drops 5%+ shows up in its own section.

Tune any of it in `config.yaml` — narrow to specific collections, require 18k
gold only, restrict to studs, set your own resale bands, add your own kill-words.

---

## Where I'd take it next

Roughly in order of value for effort:

1. **Add Poshmark, Mercari and The RealReal.** They are where secondhand Tiffany
   actually concentrates, and Marketplace is honestly not the best hunting ground
   for it. The `Source` base class exists so each is a small, self-contained
   file. This is the single biggest coverage win available.
2. **Tune the resale bands.** The built-in numbers are deliberate rough priors,
   not appraisals. Watch a few weeks of real sold prices in your area, put them
   in `search.resale_bands`, and deal detection gets much sharper. Highest
   leverage change you can make without writing code.
3. **Image-based authentication.** The heuristics here read text only. Comparing
   listing photos against reference images of genuine hallmarks would catch the
   counterfeits whose descriptions say all the right things.
4. **Push notifications** via Pushover or Telegram, for when a listing scores
   very high and very cheap — the ones worth interrupting your day for. Email is
   right for a daily digest, wrong for "this will be gone in an hour".
5. **A saved-search-per-person split**, so you and your girlfriend can watch
   different collections and get separate digests from one run.
6. **Sold-listing history from eBay** to replace the hand-tuned bands with real
   market data, computed rather than guessed.

---

## Commands

| Command | What it does |
|---|---|
| `tiffany-tracker run` | Full scan, save state, send the digest |
| `tiffany-tracker run --dry-run` | Scan and print, save nothing, send nothing |
| `tiffany-tracker queries` | Show every search query it will run |
| `tiffany-tracker links` | Print Facebook Marketplace search URLs |
| `tiffany-tracker test "<title>"` | Score one listing title — the tuning tool |
| `tiffany-tracker collections` | List the 32 known collections and their keys |
| `tiffany-tracker stats` | How many listings are being tracked |

Add `-c path/to/config.yaml` to point at a different config, `-v` for debug logs.

## Tests

```bash
pip install pytest && pytest -q
```

77 tests, all offline and deterministic. They cover the taxonomy and scoring
rules, price parsing, config and env-var expansion, query building, RSS feed
parsing, source failure handling, the new-vs-seen diffing, price-drop detection,
and digest rendering.

## Layout

```
tiffany_tracker/
  taxonomy.py     collections, materials, hallmarks, counterfeit vocabulary
  matching.py     relevance / risk / deal scoring and filtering
  query.py        one config -> 47 search queries
  store.py        SQLite: what we have seen, and price history
  digest.py       text, HTML and JSON renderers
  runner.py       fetch -> score -> diff -> notify
  cli.py          command line
  sources/
    craigslist.py public RSS feeds. No key. The zero-config source.
    ebay.py       official Browse API. Free key. The best source.
    facebook.py   link / apify / playwright. Read its header before enabling.
```
