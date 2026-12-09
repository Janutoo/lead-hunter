"""Dashboard numbers and integration status."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_services
from app.api.routes._common import ai_ready
from app.api.serializers import job_dict, lead_row
from app.leads_query import LeadFilters, build_query
from app.metrics import compute_metrics
from app.models import (
    Business,
    DiscoveryJob,
    DuplicateCandidate,
    JobStatus,
    LeadStatus,
)
from app.services import Services

router = APIRouter()


@router.get("/stats")
def stats(db: Session = Depends(get_db), svc: Services = Depends(get_services)) -> dict:
    rows = db.scalars(select(Business).where(Business.merged_into_id.is_(None))).all()
    open_dups = (
        db.scalar(
            select(func.count())
            .select_from(DuplicateCandidate)
            .where(DuplicateCandidate.status == "open")
        )
        or 0
    )
    metrics = compute_metrics(rows, svc.catalog.scoring["actionable_min_score"], open_dups)
    by_country: dict[str, int] = {}
    for b in rows:
        by_country[b.country_code] = by_country.get(b.country_code, 0) + 1
    week_ago = datetime.now(UTC) - timedelta(days=7)
    new_week = sum(
        1
        for b in rows
        if b.first_seen_at
        and b.first_seen_at.replace(tzinfo=b.first_seen_at.tzinfo or UTC) >= week_ago
    )
    latest = sorted(rows, key=lambda b: b.first_seen_at, reverse=True)[:8]
    top = db.scalars(build_query(LeadFilters(view="contact"), "score", "desc").limit(8)).all()
    to_verify = db.scalars(build_query(LeadFilters(view="verify"), "score", "desc").limit(8)).all()

    def count(view: str) -> int:
        stmt = build_query(LeadFilters(view=view)).order_by(None)
        return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    running = db.scalar(
        select(func.count())
        .select_from(DiscoveryJob)
        .where(DiscoveryJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.CANCELLING]))
    )
    jobs = db.scalars(select(DiscoveryJob).order_by(DiscoveryJob.created_at.desc()).limit(6)).all()
    contacted = sum(
        1
        for b in rows
        if b.lead_status
        in (
            LeadStatus.SKONTAKTOWANO,
            LeadStatus.ODPOWIEDZIAL,
            LeadStatus.ZAINTERESOWANY,
            LeadStatus.KLIENT,
        )
    )
    return {
        "metrics": metrics,
        "open_duplicates": open_dups,
        "by_country": by_country,
        "new_last_7_days": new_week,
        "contacted": contacted,
        "queues": {
            "contact": count("contact"),
            "verify": count("verify"),
            "running_jobs": running or 0,
        },
        "top_leads": [lead_row(b, svc.catalog) for b in top],
        "verify_leads": [lead_row(b, svc.catalog) for b in to_verify],
        "latest_leads": [lead_row(b, svc.catalog) for b in latest],
        "recent_jobs": [job_dict(j, svc.catalog) for j in jobs],
    }


@router.get("/integrations")
def integrations(svc: Services = Depends(get_services)) -> dict:
    s = svc.settings
    usage = {
        p: svc.usage.counts(p) for p in ("osm", "brave", "google_text_pro", "google_details_ent")
    }
    from app.providers.overture import describe_extracts

    def state(ok: bool) -> str:
        return "connected" if ok else "not_configured"

    return {
        "items": [
            {
                "key": "osm",
                "label": "OpenStreetMap (Overpass)",
                "status": "connected",
                "detail": f"Dzisiaj {usage['osm']['day']} / {s.overpass_daily_budget} zapytań",
                "required": True,
            },
            {
                "key": "overture",
                "label": "Overture Maps Places",
                "status": state(s.overture_enabled),
                "detail": f"{len(describe_extracts(svc.factory))} lokalnych wycinków danych",
                "required": True,
            },
            {
                "key": "brave",
                "label": "Brave Search (weryfikacja stron)",
                "status": state(s.brave_enabled),
                "detail": f"W tym miesiącu {usage['brave']['month']} / {s.brave_monthly_quota}",
                "required": False,
            },
            {
                "key": "google",
                "label": "Google Places (weryfikacja na żądanie)",
                "status": state(s.google_enabled),
                "detail": f"W tym miesiącu: wyszukiwania {usage['google_text_pro']['month']} / "
                f"{s.google_text_monthly_quota}, szczegóły "
                f"{usage['google_details_ent']['month']} / {s.google_monthly_quota}. "
                "Wyniki nie są zapisywane",
                "required": False,
            },
            {
                "key": "ai",
                "label": "Dostawca AI",
                "status": state(ai_ready(svc)),
                "detail": "Szkice wiadomości i oferty (opcjonalnie)",
                "required": False,
            },
            {
                "key": "sheets",
                "label": "Google Sheets",
                "status": state(bool(s.google_sheets_credentials_json)),
                "detail": "Opcjonalna synchronizacja",
                "required": False,
            },
            {
                "key": "whatsapp_cloud",
                "label": "WhatsApp Business Cloud API",
                "status": "unavailable",
                "detail": "Nie w MVP – tylko klik-do-czatu z ręcznym wysłaniem",
                "required": False,
            },
        ],
        "overture_extracts": describe_extracts(svc.factory),
    }
