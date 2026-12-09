"""Manual website verification: check a URL, set or clear a verdict."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_services
from app.api.routes._common import log_activity
from app.api.serializers import lead_row
from app.models import (
    Business,
)
from app.pipeline.runner import (
    apply_verification,
    rescore,
    verify_input_for,
)
from app.services import Services

router = APIRouter()


class CheckUrlIn(BaseModel):
    url: str = Field(min_length=4, max_length=500)


@router.post("/leads/{lead_id}/website/check-url")
async def website_check_url(
    lead_id: str,
    body: CheckUrlIn,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    """Our own SSRF-safe check of any URL for this lead. Result is returned, not stored."""
    from app.verification.engine import _OUTCOME_PL
    from app.verification.urls import canonicalize_url, host_of

    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    url = canonicalize_url(body.url)
    if not url:
        raise HTTPException(422, "Niepoprawny adres strony")
    kind = svc.verifier.classifier.classify(url).kind
    if kind != "official":
        return {
            "url": url,
            "kind": kind,
            "outcome": None,
            "alive": False,
            "text": "To profil społecznościowy lub katalog, a nie własna strona firmy",
        }
    c = await svc.verifier.check_url(url, verify_input_for(b, svc), "source_url")
    sig = c.signals or {}
    return {
        "url": url,
        "final_url": c.final_url,
        "host": host_of(c.final_url or url),
        "kind": kind,
        "outcome": c.outcome,
        "text": _OUTCOME_PL.get(c.outcome, c.outcome),
        "alive": c.outcome in _ALIVE,
        "confirmed": c.outcome == "verified",
        "title": sig.get("title"),
        "name_match": bool(sig.get("name_in_head")),
        "phone_match": bool(sig.get("phone_match")),
        "city_match": bool(sig.get("city_match")),
    }


_ALIVE = {"verified", "reachable", "blocked", "likely", "partial", "no_match"}
ManualSource = Literal["website", "phone", "facebook", "google_maps", "other"]


class VerdictIn(BaseModel):
    verdict: Literal["has_site", "no_site", "social_only"]
    source: ManualSource = "other"
    url: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=2000)
    confirm_without_signals: bool = False


@router.post("/leads/{lead_id}/website/verdict")
async def website_verdict(
    lead_id: str,
    body: VerdictIn,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    """Record the user's own decision. It survives every automated rescan."""
    from app.pipeline.runner import apply_manual_verdict
    from app.verification.urls import canonicalize_url

    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    url = None
    if body.verdict == "has_site":
        # Strict Google storage: a site seen in Google Maps is recorded without its URL.
        if body.url and body.source != "google_maps":
            url = canonicalize_url(body.url)
            if not url:
                raise HTTPException(422, "Niepoprawny adres strony")
            if svc.verifier.classifier.classify(url).kind != "official":
                raise HTTPException(
                    422,
                    "To profil społecznościowy lub katalog – wybierz "
                    "„Tylko social media” albo podaj własną stronę firmy",
                )
            if not body.confirm_without_signals:
                c = await svc.verifier.check_url(url, verify_input_for(b, svc), "source_url")
                if c.outcome not in _ALIVE:
                    raise HTTPException(
                        409,
                        "Strona nie odpowiada. Potwierdź mimo to, jeśli wiesz, że należy do firmy.",
                    )
        elif not body.confirm_without_signals and body.source != "google_maps":
            raise HTTPException(422, "Podaj adres strony albo potwierdź bez adresu")
    before = (b.website_status, b.lead_score)
    apply_manual_verdict(b, body.verdict, url=url, source=body.source, note=body.note)
    rescore(b, svc.catalog)
    log_activity(
        db,
        b.id,
        "manual_verdict",
        {
            "verdict": body.verdict,
            "source": body.source,
            "status_before": before[0],
            "score_before": before[1],
            "score_after": b.lead_score,
        },
    )
    return lead_row(b, svc.catalog)


@router.delete("/leads/{lead_id}/website/verdict")
async def clear_website_verdict(
    lead_id: str, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    if not b.manual_verdict:
        return lead_row(b, svc.catalog)
    old = b.manual_verdict
    b.manual_verdict = b.manual_url = b.manual_source = b.manual_note = None
    b.manual_at = None
    if b.website_reason == "manual_conflict":
        b.website_reason = None
    out = await svc.verifier.verify(verify_input_for(b, svc))
    apply_verification(db, b, out, svc.settings.strict_provider_storage)
    rescore(b, svc.catalog)
    log_activity(db, b.id, "manual_verdict_cleared", {"verdict": old})
    return lead_row(b, svc.catalog)


class RejectIn(BaseModel):
    domain: str = Field(min_length=3, max_length=255)


@router.post("/leads/{lead_id}/website/reject")
async def website_reject(
    lead_id: str,
    body: RejectIn,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    """'Zgłoś błędne dopasowanie': this domain is not the business's site. Re-classify."""
    from app.verification.urls import canonicalize_url, host_of

    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    url = canonicalize_url(body.domain)
    domain = host_of(url) if url else ""
    if not domain:
        raise HTTPException(422, "Niepoprawna domena")
    b.rejected_domains = sorted({*(b.rejected_domains or []), domain})
    if b.manual_verdict == "has_site" and b.website_domain == domain:
        b.manual_verdict = b.manual_url = b.manual_source = b.manual_note = None
        b.manual_at = None
    out = await svc.verifier.verify(verify_input_for(b, svc))
    apply_verification(db, b, out, svc.settings.strict_provider_storage)
    rescore(b, svc.catalog)
    log_activity(db, b.id, "domain_rejected", {"domain": domain, "status": b.website_status})
    return lead_row(b, svc.catalog)


class VerifyUrlIn(BaseModel):
    url: str = Field(min_length=4, max_length=500)
    origin: Literal["google_live", "brave_places", "manual"] = "manual"


@router.post("/leads/{lead_id}/verify-url")
async def verify_url(
    lead_id: str,
    body: VerifyUrlIn,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    """Our own check of a URL the user entered (origin=manual): a confirmed site is stored like
    any independently found site. URLs seen in a live provider panel are checked transiently
    and never stored (use a manual verdict to record a decision)."""
    from app.verification.engine import VERIFIED, classify
    from app.verification.urls import canonicalize_url

    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    url = canonicalize_url(body.url)
    if not url:
        raise HTTPException(422, "Niepoprawny adres strony")
    inp = verify_input_for(b, svc)
    check = await svc.verifier.check_url(url, inp, "source_url")
    if body.origin == "manual" and check.outcome == VERIFIED and not b.manual_verdict:
        out = classify([check], inp, bool(b.socials), False, probe_ran=False)
        out.evidence = [
            *(b.website_evidence or []),
            "Strona podana ręcznie i sprawdzona: potwierdzona",
        ]
        apply_verification(db, b, out, svc.settings.strict_provider_storage)
        rescore(b, svc.catalog)
        log_activity(db, b.id, "url_verified", {"outcome": check.outcome})
    return {
        "outcome": check.outcome,
        "stored": body.origin == "manual" and check.outcome == VERIFIED,
        "lead": lead_row(b, svc.catalog),
    }


@router.post("/leads/{lead_id}/brave-verify")
async def brave_verify(
    lead_id: str, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    from app.pipeline.runner import brave_check_business
    from app.verification.brave import BraveError

    if not svc.settings.brave_enabled:
        raise HTTPException(409, "Brave Search nie jest skonfigurowane")
    if not svc.usage.within_budget("brave", monthly=svc.settings.brave_monthly_quota):
        raise HTTPException(429, "Wyczerpany miesięczny budżet Brave")
    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    inp = verify_input_for(b, svc)
    name, city, country = b.name, b.city, b.country_code
    db.commit()
    try:
        status = await brave_check_business(svc, b.id, name, city, inp, country)
    except (BraveError, OSError) as e:
        raise HTTPException(502, str(e)) from e
    log_activity(db, lead_id, "brave_verified", {"status": status})
    return {"status": status}
