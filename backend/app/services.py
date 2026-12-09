"""Long-lived service objects shared by the CLI, the API and the background worker."""

from dataclasses import dataclass, field

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.catalog.loader import Catalog, get_catalog
from app.config import Settings, get_settings
from app.db import get_sessionmaker
from app.pipeline.normalize import register_place_words
from app.providers.overpass import OverpassProvider
from app.providers.overture import OvertureProvider
from app.usage import UsageTracker
from app.verification.engine import Verifier
from app.verification.safe_fetch import SafeFetcher


@dataclass
class Services:
    settings: Settings
    catalog: Catalog
    factory: sessionmaker[Session]
    http: httpx.AsyncClient
    fetcher: SafeFetcher
    usage: UsageTracker
    verifier: Verifier
    providers: dict = field(default_factory=dict)

    async def aclose(self) -> None:
        await self.http.aclose()
        await self.fetcher.aclose()


def build_services(
    settings: Settings | None = None,
    catalog: Catalog | None = None,
    factory: sessionmaker[Session] | None = None,
) -> Services:
    settings = settings or get_settings()
    catalog = catalog or get_catalog()
    factory = factory or get_sessionmaker()
    http = httpx.AsyncClient(
        headers={"User-Agent": settings.http_user_agent},
        timeout=httpx.Timeout(30.0, connect=10.0),
        follow_redirects=True,
    )
    fetcher = SafeFetcher(
        user_agent=settings.http_user_agent,
        timeout_s=settings.verify_timeout_s,
        max_bytes=settings.verify_max_bytes,
        concurrency=settings.verify_concurrency,
        per_host=settings.verify_per_host,
    )
    usage = UsageTracker(factory)
    # Town names are generic words for name matching ("Grill House Berat" has no distinctive core).
    # Registered for every configured location so results do not depend on which job ran first.
    register_place_words(
        [n for loc in catalog.locations.values() for n in (loc.name, loc.ascii_name, *loc.aliases)]
    )
    verifier = Verifier(
        fetcher,
        catalog.domains,
        probe_enabled=settings.domain_probe_enabled,
        probe_max=settings.domain_probe_max_candidates,
    )
    svc = Services(settings, catalog, factory, http, fetcher, usage, verifier)
    svc.providers = {
        "osm": OverpassProvider(settings, usage, http),
        "overture": OvertureProvider(settings, factory, http),
    }
    return svc
