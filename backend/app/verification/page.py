"""Signals extracted from a fetched web page: does it belong to the business we are checking?"""

import re
from dataclasses import asdict, dataclass

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from app.pipeline.normalize import core_tokens, fold, normalize_name

_STRONG_PARKING = (
    "domain is for sale",
    "this domain may be for sale",
    "buy this domain",
    "domena na sprzedaz",
    "domena jest na sprzedaz",
    "sedoparking",
    "parkingcrew",
    "hugedomains",
    "this domain has expired",
    "account suspended",
    "registered & hosted in",
    "parking page at",
    "ta strona jest na sprzedaz",
    "is for sale | brandbucket",
    "zasoby i informacje",
    "topic related searching",
)
# A real site behind a bot wall (Cloudflare, Sucuri, DDoS-Guard): exists, content unreadable.
_CHALLENGE = (
    "just a moment...",
    "attention required! | cloudflare",
    "checking your browser",
    "cf-chl",
    "challenge-platform",
    "ddos protection by",
    "sucuri website firewall",
    "ddos-guard",
)
# Temporary state of the business's OWN site (different from a parked domain).
_MAINTENANCE = (
    "under maintenance",
    "maintenance mode",
    "in maintenance",
    "we'll be back soon",
    "coming soon",
    "under construction",
    "w przygotowaniu",
    "strona w budowie",
    "przerwa techniczna",
    "faqja ne ndertim",
    "ne ndertim",
    "in costruzione",
)
# Parking services that redirect with JavaScript to a "lander" page (e.g. amosushi.com).
_JS_LANDER = re.compile(r"""(?:location(?:\.href)?\s*=|location\.replace\()\s*["']/lander""", re.I)
_COPYRIGHT = re.compile(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?((?:19|20)\d{2})", re.I)
_DIGIT_JOIN = re.compile(r"(?<=\d)[\s\-\.\(\)/]+(?=\d)")
_WS = re.compile(r"\s+")
_SHORT_PAGE = 600


@dataclass
class PageSignals:
    title: str
    name_in_head: bool
    name_in_body: bool
    name_partial: bool
    phone_match: bool
    city_match: bool
    placeholder: bool
    parked: bool
    text_length: int
    spam: bool = False
    maintenance: bool = False
    viewport: bool = False
    copyright_year: int | None = None
    generator: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text))


def _name_tokens(name: str) -> list[str]:
    tokens = [t for t in core_tokens(name) if len(t) >= 3]
    if not tokens:
        tokens = [t for t in normalize_name(name).split() if len(t) >= 3]
    return tokens


def is_bot_challenge(html: str | None) -> bool:
    """A bot-protection interstitial: the site exists, but our fetch cannot read it."""
    if not html:
        return False
    head = fold(html[:20_000])
    return any(m in head for m in _CHALLENGE)


def analyze_page(
    html: str,
    name: str,
    city_names: list[str],
    phone_digits: list[str],
    placeholder_markers: list[str],
    spam_markers: list[str] | tuple = (),
) -> PageSignals:
    js_lander = bool(_JS_LANDER.search(html[:50_000]))
    tree = HTMLParser(html)
    viewport = tree.css_first('meta[name="viewport"]') is not None
    gen = tree.css_first('meta[name="generator"]')
    generator = ((gen.attributes.get("content") or "")[:80] or None) if gen else None
    for node in tree.css("script, style, noscript, template"):
        node.decompose()
    title = (tree.css_first("title").text(strip=True) if tree.css_first("title") else "")[:300]
    head_parts = [title]
    for sel in (
        'meta[property="og:site_name"]',
        'meta[property="og:title"]',
        'meta[name="application-name"]',
    ):
        node = tree.css_first(sel)
        if node and node.attributes.get("content"):
            head_parts.append(node.attributes["content"])
    for node in tree.css("h1")[:3]:
        head_parts.append(node.text(strip=True))
    for node in tree.css("img[alt]")[:5]:
        alt = node.attributes.get("alt") or ""
        if "logo" in alt.lower():
            head_parts.append(alt)

    body = tree.body.text(separator=" ") if tree.body else tree.text(separator=" ")
    body = _WS.sub(" ", body)
    head_f = fold(" ".join(head_parts))
    body_f = fold(body)
    head_words = _words(head_f)
    body_words = _words(body_f)

    tokens = _name_tokens(name)
    name_in_head = bool(tokens) and all(t in head_words for t in tokens)
    name_in_body = bool(tokens) and all(t in body_words for t in tokens)
    half = max(1, (len(tokens) + 1) // 2)
    name_partial = bool(tokens) and sum(t in head_words for t in tokens) >= half

    joined = (
        _DIGIT_JOIN.sub("", body)
        + " "
        + " ".join(a.attributes.get("href", "") for a in tree.css('a[href^="tel:"]'))
    )
    joined_digits = _DIGIT_JOIN.sub("", joined)
    phone_match = any(len(d) >= 7 and d in joined_digits for d in phone_digits)

    city_match = any(fold(c) in body_f or fold(c) in head_f for c in city_names if c)

    short = len(body_f) < 4000
    markers = [fold(m) for m in placeholder_markers]
    parked = any(m in body_f or m in head_f for m in _STRONG_PARKING) or (
        js_lander and len(body_f) < _SHORT_PAGE
    )
    placeholder = parked or (short and any(m in body_f or m in head_f for m in markers))
    maintenance = short and any(m in body_f or m in head_f for m in _MAINTENANCE)
    spam_f = [fold(m) for m in spam_markers]
    # Hijacked site: gambling/SEO spam in the title or repeatedly in the body.
    spam = any(m in head_f for m in spam_f) or sum(m in body_f for m in spam_f) >= 2
    years = [int(y) for y in _COPYRIGHT.findall(body)]
    return PageSignals(
        title=title,
        name_in_head=name_in_head,
        name_in_body=name_in_body,
        name_partial=name_partial,
        phone_match=phone_match,
        city_match=city_match,
        placeholder=placeholder,
        parked=parked,
        text_length=len(body_f),
        spam=spam,
        maintenance=maintenance,
        viewport=viewport,
        copyright_year=max(years) if years else None,
        generator=generator,
    )


def title_is_bare_domain(title: str, host: str) -> bool:
    """'peshku.com', 'VUSHTRRIA.COM', 'Paradise.com' – registrar/parking style titles.
    (A brand title like 'Frizzantino' on frizzantino.al is NOT a bare domain.)"""
    t = re.sub(r"[^a-z0-9]", "", fold(title))
    h = re.sub(r"[^a-z0-9]", "", host.lower())
    return bool(t) and t == h


def name_in_domain(name: str, host: str) -> bool:
    """True when the distinctive name is in the domain ('solanda' in restorantsolanda.com)."""
    tokens = _name_tokens(name)
    joined = "".join(tokens)
    if not joined or len(joined) < 4:
        return False
    labels = [re.sub(r"[^a-z0-9]", "", lab) for lab in host.lower().split(".")[:-1]]
    return any(joined in lab or all(t in lab for t in tokens) for lab in labels if lab)
