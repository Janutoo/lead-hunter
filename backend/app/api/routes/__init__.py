"""HTTP API. No login: Lead Hunter is a local, single-user tool (see app.auth).

`public` holds routes that need nothing; every route on `api` requires the
app header (CSRF guard). Each domain lives in its own module.
"""

from fastapi import APIRouter, Depends

from app.api.routes import (
    ai,
    catalog,
    exports,
    google,
    health,
    jobs,
    leads,
    schedules,
    sheets,
    stats,
    verification,
    whatsapp,
)
from app.auth import require_app_header

public = APIRouter(prefix="/api")
public.include_router(health.router)

api = APIRouter(prefix="/api", dependencies=[Depends(require_app_header)])
for _module in (
    catalog,
    jobs,
    leads,
    whatsapp,
    exports,
    stats,
    schedules,
    ai,
    google,
    verification,
    sheets,
):
    api.include_router(_module.router)

__all__ = ["api", "public"]
