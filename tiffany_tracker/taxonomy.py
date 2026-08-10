"""Domain knowledge about Tiffany & Co. earrings.

This module is deliberately data-heavy. The quality of the whole tracker rests on
knowing what a real Tiffany earring listing looks like versus the enormous volume
of near-miss noise on resale marketplaces (Tiffany-*style* lamps, sellers named
Tiffany, "Tiffany blue" costume jewellery, and outright counterfeits).

Nothing here talks to the network. It is pure vocabulary + heuristics so it can be
unit tested offline and tuned without touching source adapters.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


# --------------------------------------------------------------------------
# Collections
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Collection:
    """A named Tiffany earring line.

    ``aliases`` carries the spellings real sellers actually type, including the
    common misspellings. ``resale_band`` is a rough *secondhand* price range in
    USD used only for deal- and risk-scoring; it is a tunable prior, not an
    appraisal, and every value can be overridden in config.
    """

    key: str
    display: str
    aliases: tuple[str, ...] = ()
    designer: str | None = None
    resale_band: tuple[int, int] | None = None
    notes: str = ""

    def all_terms(self) -> tuple[str, ...]:
        return (self.display,) + self.aliases


COLLECTIONS: tuple[Collection, ...] = (
    Collection(
        key="return_to_tiffany",
        display="Return to Tiffany",
        aliases=(
            "return to tiffany",
            "rtt heart tag",
            "heart tag earrings",
            "return to tiffany heart",
            "return to tiffany mini heart",
            "return to tiffany oval tag",
            "love bugs",
        ),
        resale_band=(90, 350),
        notes="Heart tag and oval tag motifs. Among the most counterfeited lines.",
    ),
    Collection(
        key="peretti_open_heart",
        display="Elsa Peretti Open Heart",
        aliases=(
            "open heart",
            "elsa peretti open heart",
            "peretti open heart",
            "elsa perretti open heart",
            "elsa peretti heart",
        ),
        designer="Elsa Peretti",
        resale_band=(80, 400),
        notes="Sterling and 18k variants; heavily counterfeited.",
    ),
    Collection(
        key="peretti_bean",
        display="Elsa Peretti Bean",
        aliases=("bean earrings", "elsa peretti bean", "peretti bean", "the bean"),
        designer="Elsa Peretti",
        resale_band=(90, 450),
    ),
    Collection(
        key="peretti_teardrop",
        display="Elsa Peretti Teardrop",
        aliases=("teardrop earrings", "elsa peretti teardrop", "peretti teardrop"),
        designer="Elsa Peretti",
        resale_band=(90, 500),
    ),
    Collection(
        key="peretti_diamonds_by_the_yard",
        display="Elsa Peretti Diamonds by the Yard",
        aliases=(
            "diamonds by the yard",
            "dby",
            "diamond by the yard",
            "peretti diamonds by the yard",
        ),
        designer="Elsa Peretti",
        resale_band=(400, 2500),
    ),
    Collection(
        key="peretti_starfish",
        display="Elsa Peretti Starfish",
        aliases=("starfish earrings", "peretti starfish"),
        designer="Elsa Peretti",
        resale_band=(120, 600),
    ),
    Collection(
        key="peretti_eternal_circle",
        display="Elsa Peretti Eternal Circle",
        aliases=("eternal circle", "peretti eternal circle"),
        designer="Elsa Peretti",
        resale_band=(100, 500),
    ),
    Collection(
        key="peretti_cabochon",
        display="Elsa Peretti Cabochon",
        aliases=("peretti cabochon", "elsa peretti cabochon"),
        designer="Elsa Peretti",
        resale_band=(150, 700),
    ),
    Collection(
        key="picasso_loving_heart",
        display="Paloma Picasso Loving Heart",
        aliases=("loving heart", "paloma picasso loving heart", "paloma loving heart"),
        designer="Paloma Picasso",
        resale_band=(120, 600),
    ),
    Collection(
        key="picasso_olive_leaf",
        display="Paloma Picasso Olive Leaf",
        aliases=("olive leaf", "paloma olive leaf", "paloma picasso olive leaf"),
        designer="Paloma Picasso",
        resale_band=(120, 700),
    ),
    Collection(
        key="picasso_graffiti",
        display="Paloma Picasso Graffiti",
        aliases=("paloma graffiti", "graffiti earrings", "paloma picasso graffiti"),
        designer="Paloma Picasso",
        resale_band=(100, 500),
    ),
    Collection(
        key="picasso_groove",
        display="Paloma's Groove",
        aliases=("palomas groove", "paloma groove"),
        designer="Paloma Picasso",
        resale_band=(150, 700),
    ),
    Collection(
        key="hardwear",
        display="Tiffany HardWear",
        aliases=("hardwear", "hard wear", "tiffany hardware", "hardwear ball", "hardwear link"),
        resale_band=(250, 1800),
        notes="'Hardware' is the single most common misspelling; keep both.",
    ),
    Collection(
        key="tiffany_t",
        display="Tiffany T",
        aliases=("tiffany t1", "t1 earrings", "t wire", "t smile", "tiffany t true", "t true"),
        resale_band=(300, 2500),
    ),
    Collection(
        key="knot",
        display="Tiffany Knot",
        aliases=("tiffany knot", "knot earrings", "twist knot"),
        resale_band=(300, 2500),
    ),
    Collection(
        key="victoria",
        display="Tiffany Victoria",
        aliases=("victoria earrings", "victoria vine", "victoria cluster"),
        resale_band=(900, 9000),
    ),
    Collection(
        key="soleste",
        display="Tiffany Soleste",
        aliases=("soleste earrings", "soleste studs"),
        resale_band=(900, 8000),
    ),
    Collection(
        key="atlas",
        display="Tiffany Atlas",
        aliases=("atlas earrings", "atlas pierced", "atlas open", "atlas numeric"),
        resale_band=(150, 1200),
    ),
    Collection(
        key="infinity",
        display="Tiffany Infinity",
        aliases=("infinity earrings", "tiffany infinity"),
        resale_band=(100, 500),
    ),
    Collection(
        key="keys",
        display="Tiffany Keys",
        aliases=("tiffany keys", "key earrings"),
        resale_band=(150, 1500),
    ),
    Collection(
        key="bow",
        display="Tiffany Bow",
        aliases=("bow earrings", "ribbon earrings", "tiffany bow"),
        resale_band=(120, 800),
    ),
    Collection(
        key="signature_x",
        display="Tiffany Signature X",
        aliases=("signature x", "tiffany signature", "x earrings", "kiss earrings"),
        resale_band=(120, 900),
    ),
    Collection(
        key="schlumberger",
        display="Schlumberger",
        aliases=(
            "schlumberger",
            "jean schlumberger",
            "sixteen stone",
            "schlumberger lynn",
            "schlumberger rope",
            "shlumberger",
        ),
        designer="Jean Schlumberger",
        resale_band=(1500, 20000),
        notes="High end. A cheap 'Schlumberger' listing is almost always fake or mislabeled.",
    ),
    Collection(
        key="tiffany_setting",
        display="Tiffany Setting Diamond Studs",
        aliases=(
            "tiffany setting",
            "diamond studs",
            "solitaire studs",
            "tiffany solitaire earrings",
            "tiffany diamond studs",
        ),
        resale_band=(800, 15000),
    ),
    Collection(
        key="metro",
        display="Tiffany Metro",
        aliases=("metro earrings", "tiffany metro hoop"),
        resale_band=(400, 3000),
    ),
    Collection(
        key="ziegfeld",
        display="Ziegfeld",
        aliases=("ziegfeld", "ziegfeld collection", "ziegfield"),
        resale_band=(150, 900),
    ),
    Collection(
        key="lock",
        display="Tiffany Lock",
        aliases=("tiffany lock", "lock earrings"),
        resale_band=(1500, 9000),
        notes="Introduced 2022; a 'vintage Tiffany Lock' claim is a contradiction.",
    ),
    Collection(
        key="somerset",
        display="Tiffany Somerset",
        aliases=("somerset", "somerset mesh"),
        resale_band=(150, 800),
    ),
    Collection(
        key="tiffany_1837",
        display="Tiffany 1837",
        aliases=("1837 earrings", "tiffany 1837", "1837 makers", "makers collection"),
        resale_band=(120, 900),
    ),
    Collection(
        key="smile",
        display="Tiffany Smile",
        aliases=("tiffany smile", "smile earrings"),
        resale_band=(400, 2500),
    ),
    Collection(
        key="enchant",
        display="Tiffany Enchant",
        aliases=("enchant earrings", "tiffany enchant"),
        resale_band=(200, 1500),
    ),
    Collection(
        key="wire_hoops",
        display="Tiffany Wire Hoops",
        aliases=("tiffany wire hoop", "wire hoop earrings", "tiffany hoops"),
        resale_band=(90, 600),
    ),
)

COLLECTIONS_BY_KEY: dict[str, Collection] = {c.key: c for c in COLLECTIONS}


# --------------------------------------------------------------------------
# Materials, findings, stones, hallmarks
# --------------------------------------------------------------------------

MATERIALS: dict[str, tuple[str, ...]] = {
    "sterling_silver": ("sterling silver", "sterling", "925", "ag925", ".925", "s925"),
    "gold_18k": ("18k", "18kt", "750", "18 karat", "18 ct", "au750"),
    "gold_yellow": ("yellow gold", "yg"),
    "gold_white": ("white gold", "wg"),
    "gold_rose": ("rose gold", "rg", "pink gold"),
    "platinum": ("platinum", "pt950", "plat", "950 platinum"),
    "rubedo": ("rubedo",),
    "titanium": ("titanium",),
}

BACKINGS: dict[str, tuple[str, ...]] = {
    "stud": ("stud", "studs", "post", "pierced"),
    "hoop": ("hoop", "hoops", "huggie", "huggies"),
    "drop": ("drop", "dangle", "dangling", "pendant earring"),
    "lever_back": ("lever back", "leverback", "leaver back"),
    "french_wire": ("french wire", "fish hook", "shepherd hook", "ear wire"),
    "screw_back": ("screw back", "screwback", "threaded post"),
    "omega": ("omega back", "omega clip"),
    "clip_on": ("clip on", "clip-on", "non pierced", "non-pierced"),
    "threader": ("threader", "thread through"),
    "climber": ("ear climber", "climber", "crawler", "ear cuff"),
    "jacket": ("earring jacket", "jackets"),
}

STONES: dict[str, tuple[str, ...]] = {
    "diamond": ("diamond", "diamonds", "brilliant cut"),
    "pearl": ("pearl", "pearls", "south sea", "freshwater pearl"),
    "turquoise": ("turquoise",),
    "amethyst": ("amethyst",),
    "aquamarine": ("aquamarine",),
    "tanzanite": ("tanzanite",),
    "tsavorite": ("tsavorite",),
    "morganite": ("morganite",),
    "blue_topaz": ("blue topaz", "topaz"),
    "onyx": ("onyx", "black onyx"),
    "spinel": ("black spinel", "spinel"),
    "mother_of_pearl": ("mother of pearl", "mop"),
    "rock_crystal": ("rock crystal", "quartz"),
    "carnelian": ("carnelian",),
    "jade": ("jade", "jadeite"),
    "lapis": ("lapis", "lapis lazuli"),
    "sapphire": ("sapphire", "sapphires"),
    "ruby": ("ruby", "rubies"),
    "emerald": ("emerald", "emeralds"),
}

# Evidence that the seller physically read the stamp on the piece. This must be
# *stamping language*, not the brand name itself — "Tiffany & Co earrings" is a
# claim, whereas "stamped T&CO 925" is an observation, and only the second one
# tells us anything. Keeping brand terms out of here is what stops every listing
# from earning an authenticity bonus just for naming the brand.
HALLMARKS: tuple[str, ...] = (
    "stamped",
    "hallmark",
    "hallmarked",
    "marked t&co",
    "marked tiffany",
    "signed tiffany",
    "signed t&co",
    "engraved t&co",
    "t&co stamp",
    "925 stamp",
    "purity mark",
    "makers mark",
)

# Packaging / provenance signals. Not proof, but correlated with genuine resale.
PROVENANCE_SIGNALS: tuple[str, ...] = (
    "blue box",
    "tiffany box",
    "tiffany pouch",
    "suede pouch",
    "original box",
    "original packaging",
    "receipt",
    "original receipt",
    "certificate",
    "authenticity card",
    "gift bag",
    "tiffany bag",
    "papers",
    "service record",
    "polished by tiffany",
)


# --------------------------------------------------------------------------
# Negative signals
# --------------------------------------------------------------------------

# Phrases that indicate the item is explicitly NOT authentic Tiffany. These are
# strong: a hit here should normally drop the listing entirely.
COUNTERFEIT_TERMS: tuple[str, ...] = (
    "inspired by",
    "inspired",
    "tiffany style",
    "tiffany-style",
    "style of tiffany",
    "designer inspired",
    "dupe",
    "dupes",
    "replica",
    "repro",
    "reproduction",
    "knock off",
    "knockoff",
    "look alike",
    "lookalike",
    "similar to tiffany",
    "not authentic",
    "not real",
    "unauthentic",
    "fake",
    "faux",
    "aaa quality",
    "mirror quality",
    "1:1",
    "unbranded",
    "no brand",
    "generic",
)

# Wrong product category entirely. Marketplace is flooded with these.
WRONG_CATEGORY_TERMS: tuple[str, ...] = (
    "lamp",
    "lampshade",
    "stained glass",
    "floor lamp",
    "table lamp",
    "chandelier",
    "window panel",
    "tiffany blue paint",
    "gift card",
    "shopping bag only",
    "box only",
    "empty box",
    "pouch only",
    "dust bag only",
    "ring",  # contextual; only fires when no earring term present
    "necklace",
    "bracelet",
    "pendant",
    "charm",
    "keychain",
    "perfume",
    "fragrance",
    "sunglasses",
    "watch",
)

# Terms that mean "Tiffany" refers to something other than the maison.
BRAND_AMBIGUITY_TERMS: tuple[str, ...] = (
    "tiffany blue",  # a colour, used constantly for unrelated items
    "tiffany style",
    "tiffany lamp",
    "tiffany's closet",
    "tiffanys closet",
)

# Stones that are usually a tell for costume pieces when paired with a Tiffany claim.
SIMULANT_TERMS: tuple[str, ...] = (
    "cubic zirconia",
    "cz",
    "moissanite",
    "lab created",
    "lab-created",
    "simulated diamond",
    "crystal accent",
    "rhinestone",
)

CONDITION_TERMS: dict[str, tuple[str, ...]] = {
    "new": ("new", "bnib", "brand new", "never worn", "nwt", "new with tags", "unworn"),
    "excellent": ("excellent", "like new", "mint", "barely worn", "pristine"),
    "good": ("good condition", "gently used", "lightly worn", "preowned", "pre-owned", "used"),
    "fair": ("fair", "worn", "scratches", "tarnish", "tarnished", "patina", "as is", "as-is"),
    # "single earring" deliberately lives in pair detection, not here — an
    # unpaired earring is a completeness question, not a condition one, and
    # conflating them loses the more specific reason when a listing is dropped.
    "damaged": (
        "broken",
        "damaged",
        "missing back",
        "missing backing",
        "for parts",
        "repair",
        "bent",
        "dented",
    ),
}

# Words that confirm the item really is an earring.
EARRING_TERMS: tuple[str, ...] = (
    "earring",
    "earrings",
    "ear ring",
    "ear rings",
    "studs",
    "stud",
    "hoops",
    "hoop",
    "huggie",
    "huggies",
    "drop earrings",
    "dangle earrings",
    "ear climber",
    "earring jacket",
    "threader",
)

BRAND_TERMS: tuple[str, ...] = (
    "tiffany",
    "tiffany & co",
    "tiffany and co",
    "tiffany&co",
    "t&co",
    "t & co",
)


# --------------------------------------------------------------------------
# Text utilities
# --------------------------------------------------------------------------

_PUNCT_RE = re.compile(r"[^\w\s&:.]+")
_WS_RE = re.compile(r"\s+")


def normalize(text: str | None) -> str:
    """Lowercase, strip accents, collapse punctuation and whitespace.

    Marketplace titles are full of emoji, decorative unicode and stray punctuation
    ("✨TIFFANY & Co.✨ Open-Heart Earrings!!!"). Normalizing once up front keeps
    every downstream matcher simple.
    """
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = text.replace("&amp;", "&")
    text = _PUNCT_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def contains_any(haystack: str, needles: tuple[str, ...] | list[str]) -> list[str]:
    """Return which needles appear in an already-normalized haystack.

    Uses word-boundary matching so "cz" does not fire inside "czech" and "ring"
    does not fire inside "earring".
    """
    found = []
    for needle in needles:
        n = normalize(needle)
        if not n:
            continue
        if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", haystack):
            found.append(needle)
    return found


@dataclass
class TextFeatures:
    """Everything the scorer needs, extracted from a listing's text in one pass."""

    text: str
    brand_hits: list[str] = field(default_factory=list)
    earring_hits: list[str] = field(default_factory=list)
    collections: list[str] = field(default_factory=list)
    materials: list[str] = field(default_factory=list)
    backings: list[str] = field(default_factory=list)
    stones: list[str] = field(default_factory=list)
    hallmarks: list[str] = field(default_factory=list)
    provenance: list[str] = field(default_factory=list)
    counterfeit: list[str] = field(default_factory=list)
    simulants: list[str] = field(default_factory=list)
    wrong_category: list[str] = field(default_factory=list)
    ambiguity: list[str] = field(default_factory=list)
    condition: str | None = None
    is_pair: bool | None = None


def _detect_condition(text: str) -> str | None:
    # Check most-specific/most-severe first so "new" in "like new" does not win.
    for bucket in ("damaged", "fair", "excellent", "new", "good"):
        if contains_any(text, CONDITION_TERMS[bucket]):
            return bucket
    return None


def _detect_pair(text: str) -> bool | None:
    if contains_any(text, ("single earring", "one earring", "single stud", "sold individually")):
        return False
    if contains_any(text, ("pair", "set of 2", "both earrings")):
        return True
    return None


def extract_features(title: str, description: str = "") -> TextFeatures:
    """Extract every taxonomy signal from a listing's text."""
    text = normalize(f"{title} {description}")
    feats = TextFeatures(text=text)

    feats.brand_hits = contains_any(text, BRAND_TERMS)
    feats.earring_hits = contains_any(text, EARRING_TERMS)

    for coll in COLLECTIONS:
        if contains_any(text, coll.all_terms()):
            feats.collections.append(coll.key)

    for name, terms in MATERIALS.items():
        if contains_any(text, terms):
            feats.materials.append(name)
    for name, terms in BACKINGS.items():
        if contains_any(text, terms):
            feats.backings.append(name)
    for name, terms in STONES.items():
        if contains_any(text, terms):
            feats.stones.append(name)

    feats.hallmarks = contains_any(text, HALLMARKS)
    feats.provenance = contains_any(text, PROVENANCE_SIGNALS)
    feats.counterfeit = contains_any(text, COUNTERFEIT_TERMS)
    feats.simulants = contains_any(text, SIMULANT_TERMS)
    feats.ambiguity = contains_any(text, BRAND_AMBIGUITY_TERMS)

    # "ring"/"necklace" only count as wrong-category when nothing says earring.
    wrong = contains_any(text, WRONG_CATEGORY_TERMS)
    if feats.earring_hits:
        soft = {"ring", "necklace", "bracelet", "pendant", "charm"}
        wrong = [w for w in wrong if w not in soft]
    feats.wrong_category = wrong

    feats.condition = _detect_condition(text)
    feats.is_pair = _detect_pair(text)
    return feats


def resale_band_for(collection_keys: list[str]) -> tuple[int, int] | None:
    """Widest plausible band across the matched collections."""
    bands = [
        COLLECTIONS_BY_KEY[k].resale_band
        for k in collection_keys
        if k in COLLECTIONS_BY_KEY and COLLECTIONS_BY_KEY[k].resale_band
    ]
    if not bands:
        return None
    return (min(b[0] for b in bands), max(b[1] for b in bands))
