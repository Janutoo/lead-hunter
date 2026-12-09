"""Name and text normalization for matching. Display names keep their original diacritics."""

import re
import unicodedata

from unidecode import unidecode

# Legal forms (PL, AL, IT, DE, HR, GR, ES) – removed for matching only.
_LEGAL_FORMS = [
    r"sp\.? ?z ?o\.? ?o\.?",
    r"sp\.? ?j\.?",
    r"sp\.? ?k\.?",
    r"s\.? ?c\.?",
    r"s\.? ?a\.?",
    r"sh\.? ?p\.? ?k\.?",
    r"shpk",
    r"s\.? ?r\.? ?l\.?",
    r"s\.? ?p\.? ?a\.?",
    r"gmbh",
    r"d\.? ?o\.? ?o\.?",
    r"ltd\.?",
    r"llc",
    r"pphu",
    r"p\.? ?h\.? ?u\.?",
    r"f\.? ?h\.? ?u\.?",
    r"p\.? ?p\.? ?h\.?",
]
_LEGAL_RE = re.compile(r"\b(" + "|".join(_LEGAL_FORMS) + r")(?=\s|$)", re.IGNORECASE)

# Generic category words – stripped to compute the "core" (distinctive) part of a name.
GENERIC_WORDS = {
    # food & drink
    "restaurant",
    "restorant",
    "restoran",
    "restaurante",
    "ristorante",
    "restauracja",
    "bar",
    "bars",
    "pub",
    "bistro",
    "pizzeria",
    "piceri",
    "pizza",
    "pizzaria",
    "kafe",
    "cafe",
    "caffe",
    "coffee",
    "kawiarnia",
    "kafene",
    "grill",
    "taverna",
    "tavern",
    "trattoria",
    "osteria",
    "food",
    "fast",
    "lounge",
    "club",
    "klub",
    "beach",
    "plazh",
    "lokal",
    "byrek",
    "snack",
    "cocktail",
    "cocktails",
    "fish",
    "seafood",
    "zgara",
    "karczma",
    "gospoda",
    "jadlodajnia",
    "pierogarnia",
    "kebab",
    "burger",
    "sushi",
    # lodging
    "hotel",
    "hotell",
    "hotele",
    "hostel",
    "apartment",
    "apartments",
    "apartament",
    "apartamenty",
    "apartamente",
    "apartamentet",
    "studio",
    "studios",
    "vila",
    "villa",
    "vilat",
    "guesthouse",
    "guest",
    "house",
    "rooms",
    "room",
    "dhoma",
    "pensjonat",
    "noclegi",
    "resort",
    "suites",
    "boutique",
    "residence",
    "rezidenca",
    "camping",
    "kamping",
    "rent",
    "rental",
    "rentals",
    "for",
    "accommodation",
    # services
    "firma",
    "uslugi",
    "usluga",
    "zaklad",
    "zaklady",
    "usługi",
    "service",
    "services",
    "serwis",
    "salon",
    "group",
    "company",
    "centrum",
    "center",
    "centre",
    "auto",
    "budowlana",
    "budowlane",
    "budownictwo",
    "remonty",
    "transport",
    # descriptive words (cuisine/style), not distinctive for identity
    "cuisine",
    "kuzhina",
    "kuzhine",
    "authentic",
    "traditional",
    "tradicional",
    "tradicionale",
    "family",
    "familjare",
    "albanian",
    "shqiptare",
    "shqiptar",
    "italian",
    "italiana",
    "greek",
    "local",
    "original",
    "pasticeri",
    "pasticceria",
    "pastiçeri",
    "pasta",
    "steakhouse",
    "taverne",
    "konoba",
    "kitchen",
    "kuchnia",
    "polska",
    "domowa",
    "regionalna",
    "best",
    # glue words
    "the",
    "and",
    "i",
    "e",
    "dhe",
    "di",
    "da",
    "la",
    "il",
    "of",
    "w",
    "na",
    "z",
    "by",
    "te",
}

# Place names are added at runtime from the catalog (e.g. "Lime Bar Sopot" == "Lime Bar").
PLACE_WORDS: set[str] = set()


def register_place_words(names: list[str]) -> None:
    for n in names:
        for tok in fold(n).split():
            if len(tok) >= 4:
                PLACE_WORDS.add(tok)


_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_WS_RE = re.compile(r"\s+")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip()


def fold(text: str) -> str:
    """Lowercase ASCII fold: 'Kraków' -> 'krakow', 'Łódź' -> 'lodz'."""
    return unidecode(nfc(text)).casefold()


def normalize_name(name: str) -> str:
    """Full normalized name for matching (legal forms removed, punctuation stripped)."""
    s = fold(name)
    s = _LEGAL_RE.sub(" ", s)
    s = s.replace("&", " ")
    s = _PUNCT_RE.sub(" ", s)
    return _WS_RE.sub(" ", s).strip()


def core_tokens(name: str) -> list[str]:
    """Distinctive tokens of a business name (generic category words removed)."""
    tokens = normalize_name(name).split()
    return [
        t for t in tokens if t not in GENERIC_WORDS and t not in PLACE_WORDS and not t.isdigit()
    ]


def core_name(name: str) -> str:
    """Distinctive part of the name; falls back to the full normalized name."""
    core = core_tokens(name)
    return " ".join(core) if core else normalize_name(name)


def slugify_ascii(text: str, sep: str = "") -> str:
    return sep.join(normalize_name(text).split())


def build_address(street: str | None, housenumber: str | None) -> str | None:
    if street and housenumber:
        return f"{nfc(street)} {nfc(housenumber)}"
    if street:
        return nfc(street)
    return None
