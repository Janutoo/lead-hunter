"""Lead list, detail, status changes, re-verification, duplicates."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_services
from app.api.routes._common import log_activity
from app.api.serializers import iso, lead_row
from app.leads_query import LeadFilters, build_query
from app.messages import suggested_languages
from app.models import (
    Business,
    DuplicateCandidate,
    LeadActivity,
    LeadStatus,
    MessageDraft,
    WebsiteCheck,
    WebsiteStatus,
)
from app.pipeline.runner import (
    apply_verification,
    rescore,
    verify_input_for,
)
from app.pipeline.upsert import delete_business
from app.services import Services

router = APIRouter()


def _filters_from_query(
    q: str | None = Query(default=None, max_length=200),
    country: str | None = None,
    city: list[str] = Query(default=[]),
    industry: list[str] = Query(default=[]),
    website_status: list[str] = Query(default=[]),
    website_state: list[str] = Query(default=[]),
    opportunity: list[str] = Query(default=[]),
    manual_checked: bool | None = None,
    google_checked: bool | None = None,
    lead_status: list[str] = Query(default=[]),
    min_score: int | None = None,
    has_phone: bool | None = None,
    include_chains: bool = False,
    view: Literal["best", "all", "contact", "verify", "contacted", "blocked"] = "all",
    job_id: str | None = None,
) -> LeadFilters:
    return LeadFilters(
        q=q,
        country=country,
        cities=city,
        industries=industry,
        website_statuses=website_status,
        website_states=website_state,
        opportunities=opportunity,
        manual_checked=manual_checked,
        google_checked=google_checked,
        lead_statuses=lead_status,
        min_score=min_score,
        has_phone=has_phone,
        include_chains=include_chains,
        view=view,
        job_id=job_id,
    )


@router.get("/leads")
def list_leads(
    f: LeadFilters = Depends(_filters_from_query),
    sort: str = "score",
    direction: Literal["asc", "desc"] = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    stmt = build_query(f, sort, direction)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = db.scalars(stmt.limit(page_size).offset((page - 1) * page_size)).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [lead_row(b, svc.catalog) for b in rows],
    }


@router.get("/leads/{lead_id}")
def get_lead(
    lead_id: str, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    out = lead_row(b, svc.catalog)
    checks = db.scalars(
        select(WebsiteCheck)
        .where(WebsiteCheck.business_id == lead_id)
        .order_by(WebsiteCheck.id.desc())
        .limit(40)
    ).all()
    activities = db.scalars(
        select(LeadActivity)
        .where(LeadActivity.business_id == lead_id)
        .order_by(LeadActivity.id.desc())
        .limit(100)
    ).all()
    drafts = db.scalars(
        select(MessageDraft)
        .where(MessageDraft.business_id == lead_id)
        .order_by(MessageDraft.id.desc())
        .limit(20)
    ).all()
    dups = db.scalars(
        select(DuplicateCandidate).where(
            DuplicateCandidate.status == "open",
            or_(DuplicateCandidate.a_id == lead_id, DuplicateCandidate.b_id == lead_id),
        )
    ).all()
    country = svc.catalog.countries.get(b.country_code)
    out.update(
        {
            "postcode": b.postcode,
            "lat": b.lat,
            "lon": b.lon,
            "phones": b.phones or [],
            "urls": b.urls or [],
            "opening_hours": b.opening_hours,
            "brand": b.brand,
            "categories": b.categories or [],
            "field_sources": b.field_sources or {},
            "overture_confidence": b.overture_confidence,
            "notes": b.notes,
            "website_evidence": b.website_evidence or [],
            "website_checked_at": iso(b.website_checked_at),
            "website_free_builder": b.website_free_builder,
            "lead_score_breakdown": b.lead_score_breakdown or [],
            "lead_score_explanation": b.lead_score_explanation,
            "google_place_id": b.google_place_id,
            "legal_note": country.legal_note if country else None,
            "suggested_languages": suggested_languages(b, svc.catalog),
            "sources": [
                {
                    "provider": s.provider,
                    "provider_id": s.provider_id,
                    "name": s.name,
                    "license": s.license,
                    "fetched_at": iso(s.fetched_at),
                    "datasets": s.data.get("datasets") or [],
                    "source_url": s.data.get("source_url"),
                }
                for s in b.sources
            ],
            "website_checks": [
                {
                    "method": c.method,
                    "url": c.url,
                    "final_url": c.final_url,
                    "outcome": c.outcome,
                    "http_status": c.http_status,
                    "title": (c.signals or {}).get("title"),
                    "checked_at": iso(c.checked_at),
                }
                for c in checks
            ],
            "activities": [
                {"type": a.type, "payload": a.payload, "ts": iso(a.ts)} for a in activities
            ],
            "drafts": [
                {
                    "id": d.id,
                    "language": d.language,
                    "body": d.body,
                    "provider": d.provider,
                    "model": d.model,
                    "edited": d.edited,
                    "created_at": iso(d.created_at),
                }
                for d in drafts
            ],
            "duplicate_candidates": [
                {
                    "id": d.id,
                    "other_id": d.b_id if d.a_id == lead_id else d.a_id,
                    "other_name": (
                        db.get(Business, d.b_id if d.a_id == lead_id else d.a_id) or b
                    ).name,
                    "reason": d.reason,
                    "score": d.score,
                }
                for d in dups
            ],
        }
    )
    return out


class LeadPatch(BaseModel):
    lead_status: LeadStatus | None = None
    notes: str | None = Field(default=None, max_length=10_000)


@router.patch("/leads/{lead_id}")
def patch_lead(
    lead_id: str,
    body: LeadPatch,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    if body.lead_status and body.lead_status != b.lead_status:
        log_activity(db, b.id, "status_change", {"from": b.lead_status, "to": body.lead_status})
        b.lead_status = body.lead_status
        b.status_changed_at = datetime.now(UTC)
    if body.notes is not None and body.notes != (b.notes or ""):
        b.notes = body.notes
        log_activity(db, b.id, "note", {"length": len(body.notes)})
    return lead_row(b, svc.catalog)


class BulkStatus(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=2000)
    lead_status: LeadStatus


@router.post("/leads/bulk-status")
def bulk_status(body: BulkStatus, db: Session = Depends(get_db)) -> dict:
    n = 0
    for b in db.scalars(select(Business).where(Business.id.in_(body.ids))):
        if b.lead_status != body.lead_status:
            log_activity(db, b.id, "status_change", {"from": b.lead_status, "to": body.lead_status})
            b.lead_status = body.lead_status
            b.status_changed_at = datetime.now(UTC)
            n += 1
    return {"updated": n}


@router.post("/leads/{lead_id}/confirm-no-website")
def confirm_no_website(
    lead_id: str, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    from app.pipeline.runner import apply_manual_verdict

    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    if b.website_status == WebsiteStatus.WEBSITE_FOUND and not b.manual_verdict:
        raise HTTPException(409, "Dla tej firmy znaleziono stronę – najpierw zweryfikuj ją ręcznie")
    apply_manual_verdict(
        b, "social_only" if b.socials else "no_site", url=None, source="other", note=None
    )
    log_activity(db, b.id, "manual_no_website", {})
    rescore(b, svc.catalog)
    return lead_row(b, svc.catalog)


@router.post("/leads/{lead_id}/reverify")
async def reverify(
    lead_id: str, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    out = await svc.verifier.verify(verify_input_for(b, svc))
    apply_verification(db, b, out, svc.settings.strict_provider_storage)
    rescore(b, svc.catalog)
    log_activity(db, b.id, "reverified", {"status": b.website_status})
    return lead_row(b, svc.catalog)


class BulkIds(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=50)


@router.post("/leads/bulk-reverify")
async def bulk_reverify(
    body: BulkIds, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    """Free checks again for up to 50 leads (manual verdicts are kept)."""
    import asyncio as _asyncio

    leads = [b for b in db.scalars(select(Business).where(Business.id.in_(body.ids)))]
    inputs = {b.id: verify_input_for(b, svc) for b in leads}
    sem = _asyncio.Semaphore(svc.settings.verify_concurrency)

    async def one(bid):
        async with sem:
            return bid, await svc.verifier.verify(inputs[bid])

    changed = 0
    for bid, out in await _asyncio.gather(*(one(b.id) for b in leads)):
        b = db.get(Business, bid)
        before = b.website_state
        apply_verification(db, b, out, svc.settings.strict_provider_storage)
        rescore(b, svc.catalog)
        log_activity(db, b.id, "reverified", {"status": b.website_status})
        changed += int(b.website_state != before)
    return {"checked": len(leads), "changed": changed}


@router.delete("/leads/{lead_id}")
def remove_lead(lead_id: str, db: Session = Depends(get_db)) -> dict:
    delete_business(db, lead_id, suppress=True)
    return {"deleted": lead_id}


class DuplicateAction(BaseModel):
    action: Literal["merge", "distinct"]


@router.post("/duplicates/{dup_id}")
def resolve_duplicate(
    dup_id: int,
    body: DuplicateAction,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    from app.pipeline.upsert import IngestContext, _sync_keys, rebuild_business
    from app.verification.urls import UrlClassifier

    d = db.get(DuplicateCandidate, dup_id)
    if d is None:
        raise HTTPException(404, "Nie znaleziono pary")
    if body.action == "distinct":
        d.status = "distinct"
        return {"status": "distinct"}
    a, b = db.get(Business, d.a_id), db.get(Business, d.b_id)
    keep, drop = (a, b) if (a.lead_score or 0) >= (b.lead_score or 0) else (b, a)
    for s in list(drop.sources):
        s.business_id = keep.id
    db.flush()
    db.refresh(keep)
    if drop.notes:
        keep.notes = ((keep.notes or "") + "\n" + drop.notes).strip()
    if keep.lead_status == LeadStatus.NOWY and drop.lead_status != LeadStatus.NOWY:
        keep.lead_status = drop.lead_status
    ctx = IngestContext(
        svc.catalog.countries[keep.country_code],
        svc.catalog.location(keep.location_key),
        svc.catalog.industry(keep.category_key),
        UrlClassifier(svc.catalog.domains),
    )
    rebuild_business(keep, keep.sources, ctx)
    _sync_keys(db, keep)
    d.status = "merged"
    db.delete(drop)
    rescore(keep, svc.catalog)
    log_activity(db, keep.id, "duplicate_merged", {"merged_name": drop.name})
    return {"status": "merged", "kept_id": keep.id}
