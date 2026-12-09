"""Display state of a lead's website (Website Verification 2.0).

Derived server-side from the stored status, the structured review reason and the manual verdict;
the DB enums stay unchanged. One source of truth for API, UI, scoring and exports.
"""

from app.models import Business, WebsiteStatus
from app.verification.engine import review_reason

MANUAL_HAS_SITE = "has_site"
MANUAL_NO_SITE = "no_site"
MANUAL_SOCIAL = "social_only"
MANUAL_VERDICTS = (MANUAL_HAS_SITE, MANUAL_NO_SITE, MANUAL_SOCIAL)

# key -> (Polish label, tone). Tones: site (has a website), check (needs a human),
# opportunity (no working website), neutral (not verified yet).
STATES = {
    "confirmed": ("Strona potwierdzona", "site"),
    "likely": ("Prawdopodobnie ma stronę", "check"),
    "not_found": ("Nie odnaleziono strony", "opportunity"),
    "dead": ("Strona nie działa", "opportunity"),
    "social_only": ("Tylko social media", "opportunity"),
    "needs_review": ("Wymaga weryfikacji", "check"),
    "not_checked": ("Nie sprawdzono", "neutral"),
}

_REASON_DETAIL = {
    "likely": "nazwa firmy w tytule znalezionej strony",
    "likely_hint": "podobna firma obok ma stronę",
    "likely_blocked": "strona ze źródła blokuje automatyczne sprawdzenie",
    "dead": "strona podana w źródłach nie działa",
    "maintenance": "strona firmy w budowie lub w przerwie technicznej",
    "unchecked": "strona nie odpowiedziała",
    "blocked_domain": "domena z nazwą firmy blokuje automatyczne sprawdzenie",
    "manual_conflict": "decyzja ręczna różni się od automatycznego sprawdzenia",
}


def _state(key: str, detail: str | None = None) -> dict:
    label, tone = STATES[key]
    return {"key": key, "label": label, "tone": tone, "detail": detail}


def website_state(b: Business) -> dict:
    reason = b.website_reason
    if reason == "manual_conflict":
        return _state("needs_review", _REASON_DETAIL[reason])
    if b.manual_verdict == MANUAL_HAS_SITE:
        return _state("confirmed", "potwierdzone ręcznie")
    if b.manual_verdict == MANUAL_NO_SITE:
        return _state("not_found", "brak strony potwierdzony ręcznie")
    if b.manual_verdict == MANUAL_SOCIAL:
        return _state("social_only", "potwierdzone ręcznie")
    s = b.website_status
    if s == WebsiteStatus.NOT_CHECKED:
        return _state("not_checked")
    if s == WebsiteStatus.WEBSITE_FOUND:
        if (b.website_found_confidence or 0) >= 0.7:
            return _state("confirmed")
        return _state("likely")
    if s == WebsiteStatus.WEBSITE_NEEDS_REVIEW:
        group = review_reason(s, b.website_evidence, reason)
        detail = _REASON_DETAIL.get(reason or group)
        return _state({"likely": "likely", "dead": "dead"}.get(group, "needs_review"), detail)
    if s == WebsiteStatus.INSUFFICIENT_DATA:
        return _state("needs_review", "za mało danych o firmie")
    if b.is_chain:
        # A hotel "Affiliated by Meliá" has its page on the chain's site, not its own domain.
        return _state("likely", "obiekt sieci – strona zwykle w serwisie sieci")
    if s == WebsiteStatus.SOCIAL_MEDIA_ONLY:
        return _state("social_only")
    return _state("not_found")
