"""On-demand Google verification of one lead's website (never automatic).

Everything derived from Google is transient: the place's details, its websiteUri, and even OUR
check of that URL (the URL came from Google, and persisting a status derived from it is not
established as permitted). Persisted: `place_id` (permitted), `google_checked_at` and a
`verification_attempts` row without outcome (our own usage metadata). A lasting change happens
only when the user records a manual verdict (source "Google Maps", stored without the URL).
"""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.integrations.google_places import (
    SKU,
    GoogleError,
    match_place,
    place_details,
    text_search,
)
from app.models import Business, VerificationAttempt
from app.phone import national_digits
from app.pipeline.runner import verify_input_for
from app.services import Services
from app.verification.engine import (
    _DEAD_OUTCOMES,
    MAINTENANCE,
    TIMEOUT,
    VERIFIED,
)
from app.verification.urls import canonicalize_url, host_of

TEXT, DETAILS = "google_text_pro", "google_details_ent"


class GoogleUnavailableError(Exception):
    """No API key configured (HTTP 409)."""


class GoogleQuotaExceededError(Exception):
    """Monthly cap of a SKU reached (HTTP 429)."""


def caps(svc: Services) -> dict[str, int]:
    return {
        TEXT: svc.settings.google_text_monthly_quota,
        DETAILS: svc.settings.google_monthly_quota,
    }


def quota(svc: Services, n_leads: int = 0, n_with_place: int = 0) -> dict:
    """Remaining calls this month and an estimated cost of checking n leads."""
    out: dict = {
        "enabled": svc.settings.google_enabled,
        "bulk_max": svc.settings.google_bulk_max,
        "sku": {},
    }
    need = {TEXT: max(0, n_leads - n_with_place), DETAILS: n_leads}
    total = 0.0
    for key, cap in caps(svc).items():
        used = svc.usage.counts(key)["month"]
        free = SKU[key]["free"]
        billable = max(0, used + need[key] - free) - max(0, used - free)
        cost = billable * SKU[key]["usd_per_1000"] / 1000
        total += cost
        out["sku"][key] = {
            "label": SKU[key]["label"],
            "used": used,
            "cap": cap,
            "remaining": max(0, cap - used),
            "free_per_month": free,
            "needed": need[key],
            "est_cost_usd": round(cost, 2),
        }
    out["est_cost_usd"] = round(total, 2)
    return out


def _require(svc: Services, key: str) -> None:
    if not svc.settings.google_enabled:
        raise GoogleUnavailableError("Google Places nie jest skonfigurowane")
    if not svc.usage.within_budget(key, monthly=caps(svc)[key]):
        raise GoogleQuotaExceededError(
            f"Wyczerpany miesięczny limit Google ({SKU[key]['label']}: {caps(svc)[key]})"
        )


async def _call(svc: Services, key: str, coro):
    try:
        result = await coro
    except (GoogleError, OSError):
        svc.usage.record(key, error=True)
        raise
    svc.usage.record(key)
    return result


async def google_check(
    svc: Services, session: Session, b: Business, place_id: str | None = None
) -> dict:
    """One lead. Returns a transient payload for the UI; persists only place_id + attempt."""
    _require(svc, TEXT if not (place_id or b.google_place_id) else DETAILS)
    api_key = svc.settings.google_places_api_key.get_secret_value()
    inp = verify_input_for(b, svc)
    generic = svc.verifier.is_generic(b.name)
    result: dict = {
        "attribution": "Dane: Google Maps",
        "stored": "place_id",
        "decision": None,
        "candidates": [],
        "place": None,
        "website": None,
    }

    def attempt() -> None:
        b.google_checked_at = datetime.now(UTC)
        session.add(VerificationAttempt(business_id=b.id, method="google", outcome_status=None))

    chosen = place_id or b.google_place_id
    if not chosen:
        places = await _call(
            svc,
            TEXT,
            text_search(svc.http, api_key, f"{b.name} {b.city or ''}".strip(), b.lat, b.lon),
        )
        group = svc.catalog.industries.get(b.category_key or "") or None
        m = match_place(
            places, b.name, b.lat, b.lon, group.group if group else None, b.address, generic
        )
        del places  # transient
        result["decision"] = m.decision
        result["candidates"] = [c.public() for c in m.candidates]
        if m.decision != "confident":
            attempt()
            return result
        chosen = m.best.place_id
    else:
        result["decision"] = "picked" if place_id else "stored"

    _require(svc, DETAILS)
    details = await _call(svc, DETAILS, place_details(svc.http, api_key, chosen))
    b.google_place_id = chosen  # permitted to store
    from app.pipeline.upsert import maps_search_url

    b.maps_url = maps_search_url(b.name, b.city, chosen)
    attempt()

    phone_g = details.get("internationalPhoneNumber")
    ours = {national_digits(p) for p in inp.phones}
    phone_match = bool(phone_g) and national_digits(phone_g) in ours
    result["place"] = {
        "maps_url": details.get("googleMapsUri"),
        "business_status": details.get("businessStatus"),
        "phone": phone_g,
        "phone_match": phone_match,
    }
    result["website"] = await _assess_website(svc, inp, details.get("websiteUri"))
    del details  # transient
    return result


async def _assess_website(svc: Services, inp, raw_url: str | None) -> dict:
    if not raw_url:
        return {"kind": "none", "verdict": "none", "text": "Google nie podaje strony"}
    url = canonicalize_url(raw_url)
    if not url:
        return {"kind": "none", "verdict": "none", "text": "Google nie podaje strony"}
    fc = svc.verifier.classifier.classify(url)
    if fc.kind == "social":
        return {
            "kind": "social",
            "verdict": "profile",
            "url": url,
            "host": host_of(url),
            "text": f"Google wskazuje profil {fc.social_network or 'społecznościowy'}",
        }
    if fc.kind == "directory":
        return {
            "kind": "directory",
            "verdict": "profile",
            "url": url,
            "host": host_of(url),
            "text": f"Google wskazuje portal {host_of(url)}, nie własną stronę",
        }
    # Our own SSRF-safe fetch, judged by the rules for a URL listed for this business.
    check = await svc.verifier.check_url(url, inp, "source_url")
    if check.outcome == VERIFIED:
        verdict, text = "confirmed", "Strona działa i potwierdza nazwę lub telefon firmy"
    elif check.outcome in (*_DEAD_OUTCOMES, MAINTENANCE):
        verdict, text = "dead", "Strona wskazana przez Google nie działa"
    elif check.outcome == TIMEOUT:
        verdict, text = "unchecked", "Strona nie odpowiedziała – sprawdź ręcznie"
    else:
        verdict, text = "likely", "Strona działa, ale nie potwierdza jednoznacznie nazwy firmy"
    sig = check.signals or {}
    return {
        "kind": "official",
        "verdict": verdict,
        "text": text,
        "url": url,
        "host": host_of(check.final_url or url),
        "outcome": check.outcome,
        "title": sig.get("title"),
        "name_match": bool(sig.get("name_in_head")),
        "phone_match": bool(sig.get("phone_match")),
        "city_match": bool(sig.get("city_match")),
    }
