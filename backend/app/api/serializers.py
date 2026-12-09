"""Response shaping. Missing values stay null (UI shows 'Brak danych'), never 0."""

from datetime import UTC

from app.catalog.loader import Catalog
from app.exports.columns import LEAD_STATUS_PL, WEBSITE_STATUS_PL
from app.models import Business, DiscoveryJob, JobEvent, JobUnit
from app.phone import whatsapp_link
from app.scoring.engine import OPPORTUNITY_PL
from app.verification.engine import EVIDENCE_LABELS, confidence_label, review_reason
from app.verification.state import website_state

MANUAL_SOURCE_PL = {
    "website": "strona firmy",
    "phone": "telefon",
    "facebook": "Facebook",
    "google_maps": "Google Maps",
    "other": "inne",
}


def iso(dt) -> str | None:
    """ISO time with an explicit UTC offset. SQLite returns naive datetimes; they are UTC."""
    if not dt:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


def coverage(b: Business) -> dict:
    """What has been checked, and when. Google results are never stored – only that it ran."""
    level = b.absence_evidence_level
    return {
        "sources": {"done": bool(b.providers), "providers": b.providers or []},
        "probe": {
            "done": b.website_checked_at is not None
            and (level in ("probe", "search") or b.website_status != "NOT_CHECKED"),
            "at": iso(b.website_checked_at),
        },
        "google": {
            "done": b.google_checked_at is not None,
            "at": iso(b.google_checked_at),
            "stored": False,
        },
        "brave": {"done": level == "search", "at": None},
        "manual": {
            "done": bool(b.manual_verdict),
            "verdict": b.manual_verdict,
            "source": b.manual_source,
            "source_label": MANUAL_SOURCE_PL.get(b.manual_source or "", b.manual_source),
            "at": iso(b.manual_at),
            "note": b.manual_note,
        },
    }


def lead_row(b: Business, catalog: Catalog) -> dict:
    ind = catalog.industries.get(b.category_key or "")
    loc = catalog.locations.get(b.location_key or "")
    phone = b.phones[0] if b.phones else None
    return {
        "id": b.id,
        "name": b.name,
        "country": b.country_code,
        "city": b.city,
        "location_key": b.location_key,
        "region": b.region,
        "address": b.address,
        "industry_key": b.category_key,
        "industry": ind.label_pl if ind else None,
        "phone_e164": b.phone_e164,
        "phone_display": phone["national"] if phone else None,
        "phone_type": phone["type"] if phone else None,
        "website_status": b.website_status,
        "website_status_label": WEBSITE_STATUS_PL.get(b.website_status, b.website_status),
        "website_url": b.website_url,
        "website_dead": review_reason(b.website_status, b.website_evidence, b.website_reason)
        == "dead",
        "website_review_reason": review_reason(
            b.website_status, b.website_evidence, b.website_reason
        ),
        "website_reason": b.website_reason,
        "website_state": website_state(b),
        "opportunity_type": b.opportunity_type,
        "opportunity_label": OPPORTUNITY_PL.get(b.opportunity_type or ""),
        "coverage": coverage(b),
        "manual_verdict": b.manual_verdict,
        "website_found_confidence": b.website_found_confidence,
        "absence_evidence_level": b.absence_evidence_level,
        "absence_evidence_label": EVIDENCE_LABELS.get(b.absence_evidence_level)
        if b.absence_evidence_level
        else None,
        "confidence_label": confidence_label(
            b.website_status,
            b.website_found_confidence,
            b.absence_evidence_level,
            b.website_evidence,
            b.website_reason,
        ),
        "socials": b.socials or {},
        "lead_score": b.lead_score,
        "lead_score_band": b.lead_score_band,
        "lead_status": b.lead_status,
        "lead_status_label": LEAD_STATUS_PL.get(b.lead_status, b.lead_status),
        "providers": b.providers or [],
        "is_chain": b.is_chain,
        "reviews_count": None,
        "rating": None,
        "first_seen_at": iso(b.first_seen_at),
        "updated_at": iso(b.updated_at),
        "source_url": b.source_url,
        "maps_url": b.maps_url,
        # Any valid number can have WhatsApp (incl. Business on landlines) – never confirmed.
        "whatsapp_available": bool(b.phone_e164),
        "whatsapp_url": whatsapp_link(b.phone_e164) if b.phone_e164 else None,
        "tourism_location": bool(loc and loc.tourism_weight >= 0.8),
    }


def job_dict(
    job: DiscoveryJob,
    catalog: Catalog,
    units: list[JobUnit] | None = None,
    events: list[JobEvent] | None = None,
) -> dict:
    p = job.params or {}
    out = {
        "id": job.id,
        "kind": job.kind,
        "status": job.status,
        "phase": job.phase,
        "params": p,
        "country_label": catalog.countries[p["country"]].name_pl
        if p.get("country") in catalog.countries
        else p.get("country"),
        "location_labels": [
            catalog.locations[k].name for k in p.get("locations", []) if k in catalog.locations
        ],
        "industry_labels": [
            catalog.industries[k].label_pl
            for k in p.get("industries", [])
            if k in catalog.industries
        ],
        "counters": job.counters or {},
        "summary": job.summary or {},
        "current_provider": job.current_provider,
        "current_location": job.current_location,
        "cancel_requested": job.cancel_requested,
        "error": job.error,
        "created_at": iso(job.created_at),
        "started_at": iso(job.started_at),
        "finished_at": iso(job.finished_at),
        "parent_job_id": job.parent_job_id,
        "schedule_id": job.schedule_id,
    }
    if units is not None:
        out["units"] = [
            {
                "location_key": u.location_key,
                "location": catalog.locations[u.location_key].name
                if u.location_key in catalog.locations
                else u.location_key,
                "industry_key": u.industry_key,
                "industry": catalog.industries[u.industry_key].label_pl
                if u.industry_key in catalog.industries
                else u.industry_key,
                "provider": u.provider,
                "status": u.status,
                "found": u.found,
                "new": u.new,
                "updated": u.updated,
                "note": u.note,
            }
            for u in units
        ]
    if events is not None:
        out["events"] = [{"ts": iso(e.ts), "level": e.level, "message": e.message} for e in events]
    return out
