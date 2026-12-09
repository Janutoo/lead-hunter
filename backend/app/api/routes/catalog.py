"""Catalog of countries, cities and business categories."""

from fastapi import APIRouter, Depends

from app.api.deps import get_services
from app.api.routes._common import ai_ready
from app.exports.columns import LEAD_STATUS_PL, WEBSITE_STATUS_PL
from app.messages import LANGUAGES, TEMPLATE_LANGUAGES
from app.services import Services
from app.verification.engine import EVIDENCE_LABELS

router = APIRouter()


@router.get("/catalog")
def catalog(svc: Services = Depends(get_services)) -> dict:
    c = svc.catalog
    groups: dict[str, dict] = {}
    for ind in c.industries.values():
        g = groups.setdefault(
            ind.group, {"key": ind.group, "label": ind.group_label_pl, "industries": []}
        )
        g["industries"].append(
            {
                "key": ind.key,
                "label": ind.label_pl,
                "approximate": ind.approximate,
                "note": ind.note,
            }
        )
    return {
        "countries": [
            {
                "code": co.code,
                "name": co.name_pl,
                "name_local": co.name_local,
                "message_languages": co.message_languages,
                "legal_note": co.legal_note,
                "locations": [
                    {
                        "key": loc.key,
                        "name": loc.name,
                        "region": loc.region,
                        "radius_m": loc.radius_m,
                        "priority": loc.priority,
                    }
                    for loc in c.locations_for(co.code)
                ],
            }
            for co in c.countries.values()
            if co.enabled
        ],
        "industry_groups": list(groups.values()),
        "website_statuses": [{"key": k, "label": v} for k, v in WEBSITE_STATUS_PL.items()],
        "lead_statuses": [{"key": k, "label": v} for k, v in LEAD_STATUS_PL.items()],
        "evidence_levels": [{"key": k, "label": v} for k, v in EVIDENCE_LABELS.items()],
        "languages": [{"key": k, "label": v} for k, v in LANGUAGES.items()],
        "template_languages": list(TEMPLATE_LANGUAGES),
        "capabilities": {
            "reviews": False,
            "reviews_note": "Aktywne źródła nie udostępniają opinii do zapisu",
            "brave": svc.settings.brave_enabled,
            "google_live": svc.settings.google_enabled,
            "google_bulk_max": svc.settings.google_bulk_max,
            "ai": ai_ready(svc),
            "sheets": bool(svc.settings.google_sheets_credentials_json),
        },
    }
