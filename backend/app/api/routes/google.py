"""On-demand Google Places checks (transient, place_id only)."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_services
from app.api.routes._common import log_activity
from app.api.serializers import lead_row
from app.models import (
    Business,
)
from app.services import Services

router = APIRouter()


class GoogleCheckIn(BaseModel):
    # A candidate the user picked from an ambiguous result (validated by the client module).
    place_id: str | None = Field(default=None, max_length=300)


def _google_errors(e: Exception) -> HTTPException:
    from app.integrations.google_places import GoogleError
    from app.integrations.google_verify import GoogleQuotaExceededError, GoogleUnavailableError

    if isinstance(e, GoogleUnavailableError):
        return HTTPException(409, str(e))
    if isinstance(e, GoogleQuotaExceededError):
        return HTTPException(429, str(e))
    if isinstance(e, GoogleError):
        return HTTPException(502, str(e))
    return HTTPException(502, f"Błąd połączenia z Google: {e}")


@router.get("/google/quota")
def google_quota(
    n: int = Query(1, ge=0, le=500),
    with_place: int = Query(0, ge=0, le=500),
    svc: Services = Depends(get_services),
) -> dict:
    from app.integrations.google_verify import quota

    return quota(svc, n, min(with_place, n))


@router.post("/leads/{lead_id}/google-check")
async def google_check_lead(
    lead_id: str,
    body: GoogleCheckIn | None = None,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    """Live Google lookup. The response is shown once and discarded; the lead's status,
    score and URL do not change. Only place_id and the check time are stored."""
    from app.integrations.google_places import GoogleError
    from app.integrations.google_verify import (
        GoogleQuotaExceededError,
        GoogleUnavailableError,
        google_check,
    )

    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    try:
        result = await google_check(svc, db, b, (body.place_id if body else None) or None)
    except (GoogleUnavailableError, GoogleQuotaExceededError, GoogleError, OSError) as e:
        raise _google_errors(e) from e
    from app.integrations.google_verify import quota

    # No outcome logged: Google-derived results are not stored.
    log_activity(db, b.id, "google_checked", {})
    return {**result, "quota": quota(svc), "lead": lead_row(b, svc.catalog)}


class GoogleBulkIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=25)


@router.post("/google/bulk")
async def google_bulk(
    body: GoogleBulkIn, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    """At most 25 leads per request, run only on the user's click. Only confident matches go on
    to Place Details; ambiguous ones are listed for a manual pick. Results are transient."""
    from app.integrations.google_places import GoogleError
    from app.integrations.google_verify import (
        GoogleQuotaExceededError,
        GoogleUnavailableError,
        google_check,
        quota,
    )

    if not svc.settings.google_enabled:
        raise HTTPException(409, "Google Places nie jest skonfigurowane")
    if len(body.ids) > svc.settings.google_bulk_max:
        raise HTTPException(422, f"Maksymalnie {svc.settings.google_bulk_max} firm naraz")
    items, stopped = [], None
    for bid in dict.fromkeys(body.ids):
        b = db.get(Business, bid)
        if b is None:
            continue
        try:
            r = await google_check(svc, db, b)
        except GoogleQuotaExceededError as e:
            stopped = str(e)
            break
        except (GoogleError, OSError) as e:
            items.append({"id": b.id, "name": b.name, "error": str(e)})
            continue
        except GoogleUnavailableError as e:
            raise HTTPException(409, str(e)) from e
        db.commit()  # usage counters are written in their own session (SQLite: one writer)
        items.append({"id": b.id, "name": b.name, "city": b.city, **r})
    return {"items": items, "stopped": stopped, "quota": quota(svc)}
