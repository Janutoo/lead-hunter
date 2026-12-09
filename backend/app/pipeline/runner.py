"""Discovery job runner: fetch → normalize/dedup/upsert → verify websites → score → metrics.

Progress counters are real values written to the job row as work happens. A failing provider
fails only its unit; the job continues and ends as `partial`.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, object_session

from app.catalog.loader import Catalog
from app.db import session_scope
from app.metrics import NO_SITE, compute_metrics
from app.models import (
    Business,
    DiscoveryJob,
    DuplicateCandidate,
    EvidenceLevel,
    JobBusiness,
    JobEvent,
    JobStatus,
    JobUnit,
    LeadActivity,
    LocationCoverage,
    VerificationAttempt,
    WebsiteCheck,
    WebsiteStatus,
)
from app.pipeline.chains import detect_chain
from app.pipeline.dedup import haversine_m
from app.pipeline.upsert import IngestContext, ingest
from app.providers.base import ProviderError, ProviderUnavailableError, SearchArea
from app.scoring.engine import score_business
from app.services import Services
from app.verification.brave import BraveError, brave_search_urls
from app.verification.engine import (
    VERIFIED,
    VerifyInput,
    VerifyOutput,
    classify,
)
from app.verification.state import MANUAL_HAS_SITE, MANUAL_NO_SITE, website_state
from app.verification.urls import UrlClassifier, host_of

log = logging.getLogger(__name__)

VERIFY_RECHECK_DAYS = 14


class JobParams(BaseModel):
    country: str
    locations: list[str] = Field(default_factory=list)
    industries: list[str]
    max_results: int = Field(default=200, ge=1, le=2000)
    radius_m: int | None = Field(default=None, ge=300, le=50_000)
    providers: list[str] | None = None
    verify: bool = True
    use_brave: bool = True
    force_refresh: bool = False
    smart: bool = False

    @field_validator("country")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()

    @model_validator(mode="after")
    def _non_empty(self):
        if not self.industries:
            raise ValueError("Wybierz co najmniej jedną branżę")
        if not self.smart and not self.locations:
            raise ValueError("Wybierz co najmniej jedną miejscowość")
        return self

    def validate_against(self, catalog: Catalog) -> "JobParams":
        if self.country not in catalog.countries:
            raise ValueError(f"Nieznany kraj: {self.country}")
        for key in self.industries:
            catalog.industry(key)
        for key in self.locations:
            loc = catalog.location(key)
            if loc.country != self.country:
                raise ValueError(f"{loc.name} nie leży w kraju {self.country}")
        if self.smart and not self.locations:
            self.locations = [loc.key for loc in catalog.locations_for(self.country)]
        if not self.locations:
            raise ValueError("Brak skonfigurowanych miejscowości dla tego kraju")
        return self


def create_job(
    session: Session,
    params: JobParams,
    catalog: Catalog,
    kind: str = "manual",
    schedule_id: int | None = None,
    parent_job_id: str | None = None,
) -> DiscoveryJob:
    params = params.validate_against(catalog)
    job = DiscoveryJob(
        kind=kind,
        params=params.model_dump(),
        status=JobStatus.QUEUED,
        counters={},
        schedule_id=schedule_id,
        parent_job_id=parent_job_id,
    )
    session.add(job)
    session.flush()
    return job


class _JobContext:
    def __init__(self, svc: Services, job_id: str):
        self.svc = svc
        self.job_id = job_id
        self.counters = {
            "units_total": 0,
            "units_done": 0,
            "units_failed": 0,
            "units_skipped": 0,
            "found": 0,
            "processed": 0,
            "new": 0,
            "updated": 0,
            "duplicates_merged": 0,
            "duplicate_candidates": 0,
            "suppressed": 0,
            "to_verify": 0,
            "verified": 0,
            "brave_checked": 0,
            "errors": 0,
        }

    def event(self, message: str, level: str = "info") -> None:
        log.log(
            logging.WARNING if level != "info" else logging.INFO,
            "[job %s] %s",
            self.job_id[:8],
            message,
        )
        with session_scope(self.svc.factory) as s:
            s.add(JobEvent(job_id=self.job_id, message=message, level=level))

    def update(self, **fields) -> None:
        with session_scope(self.svc.factory) as s:
            job = s.get(DiscoveryJob, self.job_id)
            job.counters = dict(self.counters)
            for k, v in fields.items():
                setattr(job, k, v)

    def cancelled(self) -> bool:
        with session_scope(self.svc.factory) as s:
            return bool(
                s.scalar(
                    select(DiscoveryJob.cancel_requested).where(DiscoveryJob.id == self.job_id)
                )
            )


def _coverage_fresh(
    session: Session, location_key: str, industry_key: str, providers: list[str], days: int
) -> datetime | None:
    cutoff = datetime.now(UTC) - timedelta(days=days)
    rows = session.scalars(
        select(LocationCoverage).where(
            LocationCoverage.location_key == location_key,
            LocationCoverage.industry_key == industry_key,
            LocationCoverage.provider.in_(providers),
        )
    ).all()
    if len(rows) < len(providers):
        return None
    oldest = min(
        r.last_completed_at.replace(tzinfo=r.last_completed_at.tzinfo or UTC) for r in rows
    )
    return oldest if oldest >= cutoff else None


def duplicate_hints(session: Session | None, b: Business) -> list[tuple[str, str]]:
    """Verified sites of open duplicate candidates ('Liman' 86 m away has liman.al)."""
    if session is None:
        return []
    pairs = session.scalars(
        select(DuplicateCandidate).where(
            DuplicateCandidate.status == "open",
            (DuplicateCandidate.a_id == b.id) | (DuplicateCandidate.b_id == b.id),
        )
    ).all()
    hints: list[tuple[str, str]] = []
    for d in pairs:
        other = session.get(Business, d.b_id if d.a_id == b.id else d.a_id)
        if (
            other is None
            or other.website_status != WebsiteStatus.WEBSITE_FOUND
            or not other.website_url
            or (other.website_found_confidence or 0) < 0.8
        ):
            continue
        label = other.name
        if None not in (b.lat, b.lon, other.lat, other.lon):
            label += f", {round(haversine_m(b.lat, b.lon, other.lat, other.lon))} m"
        hints.append((other.website_url, label))
    return hints


def verify_input_for(b: Business, svc: Services) -> VerifyInput:
    country = svc.catalog.countries[b.country_code]
    loc = svc.catalog.locations.get(b.location_key or "")
    aliases = []
    if loc and loc.ascii_name != loc.name:
        aliases.append(loc.ascii_name)
    if loc:
        aliases.extend(a for a in loc.aliases if a not in aliases)
    for src in b.sources:
        city = src.data.get("city")
        if city and city not in aliases and city != b.city:
            aliases.append(city)
    return VerifyInput(
        name=b.name,
        city=b.city,
        city_aliases=aliases,
        phones=[p["e164"] for p in b.phones or []],
        urls=list(b.urls or []),
        tlds=country.tlds,
        has_address=bool(b.address),
        other_places=[
            n
            for other in svc.catalog.locations_for(b.country_code)
            if other.key != b.location_key
            for n in (other.name, other.ascii_name, *other.aliases)
        ],
        group=(svc.catalog.industries.get(b.category_key or "") or None)
        and svc.catalog.industries[b.category_key].group,
        hints=duplicate_hints(object_session(b), b),
        rejected_domains=list(b.rejected_domains or []),
        known_url=b.website_url,
        known_confirmed=b.website_status == WebsiteStatus.WEBSITE_FOUND
        or any(
            "potwierdzona" in e and ("Wcześniej" in e or "wcześniej" in e)
            for e in b.website_evidence or []
        ),
    )


def apply_verification(session: Session, b: Business, out: VerifyOutput, strict: bool) -> None:
    """Store our own verification result. A manual verdict always wins: the automated result
    is kept in the check history, and a contradiction flags the lead for review."""
    before = b.website_status
    for c in out.checks:
        keep_url = c.method != "brave_search" or (not strict and c.outcome == VERIFIED)
        session.add(
            WebsiteCheck(
                business_id=b.id,
                method=c.method,
                url=c.url if keep_url else None,
                http_status=c.http_status,
                final_url=c.final_url if keep_url else None,
                outcome=c.outcome,
                signals={k: v for k, v in (c.signals or {}).items() if k != "title"}
                if not keep_url
                else c.signals,
            )
        )
    b.website_checked_at = datetime.now(UTC)
    if b.manual_verdict:
        auto_site = out.status == WebsiteStatus.WEBSITE_FOUND
        conflict = (b.manual_verdict != MANUAL_HAS_SITE and auto_site) or (
            b.manual_verdict == MANUAL_HAS_SITE and out.dead_site
        )
        if conflict:
            note = (
                "Automatyczne sprawdzenie znalazło stronę, a decyzja ręczna mówi „brak strony”"
                if auto_site
                else "Automatyczne sprawdzenie: strona wskazana ręcznie nie działa"
            )
            if note not in (b.website_evidence or []):
                b.website_evidence = [*(b.website_evidence or []), note]
            b.website_reason = "manual_conflict"
        elif b.website_reason == "manual_conflict":
            b.website_reason = None
        return
    b.website_status = out.status
    b.website_found_confidence = out.found_confidence
    b.absence_evidence_level = out.evidence_level
    b.website_free_builder = out.free_builder
    b.website_evidence = out.evidence
    b.website_reason = out.reason
    b.website_quality = out.quality
    search_derived = out.website_url and any(
        c.method == "brave_search" and (c.final_url or c.url) == out.website_url for c in out.checks
    )
    if out.website_url and not (strict and search_derived):
        b.website_url = out.website_url
        b.website_domain = host_of(out.website_url)
    else:
        b.website_url = None
        b.website_domain = None
    if before not in (WebsiteStatus.NOT_CHECKED, out.status):
        session.add(
            LeadActivity(
                business_id=b.id,
                type="website_status_change",
                payload={"from": before, "to": out.status, "score_before": b.lead_score},
            )
        )


def apply_manual_verdict(
    b: Business, verdict: str, *, url: str | None, source: str, note: str | None
) -> None:
    """The user's own decision. Status, evidence and score follow it until changed by the user."""
    b.manual_verdict = verdict
    b.manual_url = url
    b.manual_source = source
    b.manual_note = note
    b.manual_at = datetime.now(UTC)
    if b.website_reason == "manual_conflict":
        b.website_reason = None
    line = {
        MANUAL_HAS_SITE: "Strona potwierdzona ręcznie",
        MANUAL_NO_SITE: "Brak strony potwierdzony ręcznie",
    }.get(verdict, "Tylko media społecznościowe – potwierdzone ręcznie")
    b.website_evidence = [*(b.website_evidence or []), f"{line} (źródło: {source})"]
    if verdict == MANUAL_HAS_SITE:
        b.website_status = WebsiteStatus.WEBSITE_FOUND
        b.website_found_confidence = 1.0
        b.absence_evidence_level = None
        b.website_reason = None
        b.website_url = url
        b.website_domain = host_of(url) if url else None
    else:
        b.website_status = (
            WebsiteStatus.SOCIAL_MEDIA_ONLY if b.socials else WebsiteStatus.NO_WEBSITE_DISCOVERED
        )
        b.website_found_confidence = None
        b.absence_evidence_level = EvidenceLevel.MANUAL
        b.website_reason = None
        b.website_url = None
        b.website_domain = None
        b.website_quality = None


def rescore(b: Business, catalog: Catalog) -> None:
    if not b.is_chain:
        chain = detect_chain(b.name, b.urls or [], catalog.domains)
        if chain:
            b.is_chain, b.brand = True, b.brand or chain.title()
    industry = catalog.industries.get(b.category_key or "")
    location = catalog.locations.get(b.location_key or "")
    res = score_business(b, industry, location, catalog.scoring)
    b.lead_score = res.score
    b.lead_score_band = res.band
    b.lead_score_breakdown = res.breakdown
    b.lead_score_explanation = res.explanation
    b.opportunity_type = res.opportunity
    b.website_state = website_state(b)["key"]


async def run_job(job_id: str, svc: Services) -> None:
    ctx = _JobContext(svc, job_id)
    with session_scope(svc.factory) as s:
        job = s.get(DiscoveryJob, job_id)
        if job is None:
            raise ValueError(f"Brak zadania {job_id}")
        params = JobParams(**job.params)
        restarted = (
            s.scalar(select(func.count()).select_from(JobUnit).where(JobUnit.job_id == job_id)) or 0
        )
        if restarted:
            # Interrupted by a server restart: re-run cleanly (ingest is idempotent, OSM responses
            # are cached and Overture extracts are local, so this is cheap).
            s.execute(delete(JobUnit).where(JobUnit.job_id == job_id))
            s.execute(delete(JobBusiness).where(JobBusiness.job_id == job_id))
        job.status = JobStatus.RUNNING
        job.started_at = job.started_at or datetime.now(UTC)
        job.phase = "discovery"
    if restarted:
        ctx.event("Wznowiono zadanie po restarcie serwera", "warning")
    try:
        await _run(ctx, params)
    except asyncio.CancelledError:
        # Server shutdown, not a user decision: leave the job RUNNING so the worker re-queues it
        # on the next start. Only cancel_requested produces a CANCELLED status (handled in _run).
        ctx.update(phase="interrupted")
        raise
    except Exception as e:  # noqa: BLE001 – job must end in a visible state
        log.exception("Job %s failed", job_id)
        ctx.counters["errors"] += 1
        ctx.event(f"Zadanie przerwane błędem: {e}", "error")
        ctx.update(
            status=JobStatus.FAILED, error=str(e)[:2000], finished_at=datetime.now(UTC), phase=None
        )


_INGEST_COUNTERS = {"new": "new", "merged": "duplicates_merged", "updated": "updated"}


class _DiscoveryRun:
    """One discovery job: plan → discover → keep the best N → verify → score → summarize."""

    def __init__(self, ctx: _JobContext, params: JobParams) -> None:
        self.ctx = ctx
        self.svc = ctx.svc
        self.params = params
        self.catalog = ctx.svc.catalog
        self.country = self.catalog.countries[params.country]
        self.classifier = UrlClassifier(self.catalog.domains)
        self.plan: list[tuple[str, str, str]] = []  # (location, industry, provider)
        self.touched: dict[str, bool] = {}  # business id -> created by this job
        self.cancelled = False
        self.limit_hit = False
        self.unique_found = 0
        self.not_selected = 0
        # All providers are ingested before choosing results, so the best N are kept rather
        # than whichever provider answered first. The cap only protects against huge areas.
        self.ingest_cap = 20_000 if params.smart else max(params.max_results * 3, 600)

    # ---- plan --------------------------------------------------------------------------
    def plan_units(self) -> None:
        provider_keys = self.params.providers or list(self.svc.providers)
        for loc_key in self.params.locations:
            for ind_key in self.params.industries:
                industry = self.catalog.industry(ind_key)
                usable = [
                    p
                    for p in provider_keys
                    if p in self.svc.providers
                    and self.svc.providers[p].supports(self.country, industry)
                ]
                if not self._skip_if_fresh(loc_key, ind_key, usable):
                    self.plan.extend((loc_key, ind_key, p) for p in usable)
        self.ctx.counters["units_total"] = len(self.plan)
        self.ctx.update()
        self.ctx.event(
            f"Plan: {len(self.plan)} zapytań ({len(self.params.locations)} miejscowości × "
            f"{len(self.params.industries)} branż × dostawcy)"
        )

    def _skip_if_fresh(self, loc_key: str, ind_key: str, usable: list[str]) -> bool:
        """Smart mode skips location × industry pairs searched recently."""
        if not self.params.smart or self.params.force_refresh:
            return False
        with session_scope(self.svc.factory) as s:
            fresh = _coverage_fresh(
                s, loc_key, ind_key, usable, self.svc.settings.smart_freshness_days
            )
        if not fresh:
            return False
        days = (datetime.now(UTC) - fresh).days
        with session_scope(self.svc.factory) as s:
            for p in usable:
                s.add(
                    JobUnit(
                        job_id=self.ctx.job_id,
                        location_key=loc_key,
                        industry_key=ind_key,
                        provider=p,
                        status="skipped",
                        note=f"pominięto – sprawdzone {days} dni temu",
                    )
                )
        self.ctx.counters["units_skipped"] += len(usable)
        return True

    # ---- discovery ---------------------------------------------------------------------
    async def discover(self) -> None:
        for loc_key, ind_key, prov_key in self.plan:
            if self.ctx.cancelled():
                self.cancelled = True
                break
            if len(self.touched) >= self.ingest_cap:
                self.limit_hit = True
                break
            await self._run_unit(loc_key, ind_key, prov_key)
            self.ctx.update()
        if self.limit_hit:
            self.ctx.event(
                f"Osiągnięto bezpieczny limit {self.ingest_cap} rekordów – pozostałe zapytania "
                "pominięto",
                "warning",
            )

    async def _run_unit(self, loc_key: str, ind_key: str, prov_key: str) -> None:
        location = self.catalog.location(loc_key)
        industry = self.catalog.industry(ind_key)
        provider = self.svc.providers[prov_key]
        with session_scope(self.svc.factory) as s:
            unit = JobUnit(
                job_id=self.ctx.job_id,
                location_key=loc_key,
                industry_key=ind_key,
                provider=prov_key,
                status="running",
                started_at=datetime.now(UTC),
            )
            s.add(unit)
            s.flush()
            unit_id = unit.id
        self.ctx.update(current_location=location.name, current_provider=provider.label)
        label = f"{location.name} · {industry.label_pl} · {provider.label}"
        tally = {"found": 0, "new": 0, "updated": 0}
        try:
            area = SearchArea(location=location, radius_m=self.params.radius_m or location.radius_m)
            kwargs = {"progress": self.ctx.event} if prov_key == "overture" else {}
            ingest_ctx = IngestContext(self.country, location, industry, self.classifier)
            await self._ingest_stream(provider.search(area, industry, **kwargs), ingest_ctx, tally)
            self._finish_unit(unit_id, loc_key, ind_key, prov_key, tally)
            self.ctx.event(f"{label}: {tally['found']} rekordów ({tally['new']} nowych)")
        except (ProviderUnavailableError, ProviderError, OSError) as e:
            self.ctx.counters["units_failed"] += 1
            self.ctx.counters["errors"] += 1
            with session_scope(self.svc.factory) as s:
                u = s.get(JobUnit, unit_id)
                u.status, u.note, u.found = "failed", str(e)[:1000], tally["found"]
                u.finished_at = datetime.now(UTC)
            self.ctx.event(f"{label}: błąd – {e}", "error")

    async def _ingest_stream(self, places, ingest_ctx: IngestContext, tally: dict) -> None:
        counters = self.ctx.counters
        session = self.svc.factory()
        try:
            batch = 0
            async for raw in places:
                tally["found"] += 1
                counters["found"] += 1
                res = ingest(session, raw, ingest_ctx)
                counters["processed"] += 1
                if res.outcome == "suppressed":
                    counters["suppressed"] += 1
                    continue
                if not res.business_id:
                    continue
                if res.outcome in _INGEST_COUNTERS:
                    counters[_INGEST_COUNTERS[res.outcome]] += 1
                    tally["new" if res.outcome == "new" else "updated"] += 1
                counters["duplicate_candidates"] += len(res.candidates or [])
                self.touched.setdefault(res.business_id, res.outcome == "new")
                batch += 1
                if batch >= 25:
                    session.commit()
                    batch = 0
                    self.ctx.update()
                if len(self.touched) >= self.ingest_cap:
                    self.limit_hit = True
                    break
            session.commit()
        finally:
            session.close()

    def _finish_unit(
        self, unit_id: int, loc_key: str, ind_key: str, prov_key: str, tally: dict
    ) -> None:
        now = datetime.now(UTC)
        with session_scope(self.svc.factory) as s:
            u = s.get(JobUnit, unit_id)
            u.status, u.found, u.new, u.updated = (
                "completed",
                tally["found"],
                tally["new"],
                tally["updated"],
            )
            u.finished_at = now
            cov = s.scalar(
                select(LocationCoverage).where(
                    LocationCoverage.location_key == loc_key,
                    LocationCoverage.industry_key == ind_key,
                    LocationCoverage.provider == prov_key,
                )
            )
            if cov is None:
                cov = LocationCoverage(
                    location_key=loc_key, industry_key=ind_key, provider=prov_key
                )
                s.add(cov)
            cov.last_completed_at = now
            cov.results = tally["found"]
        self.ctx.counters["units_done"] += 1

    # ---- choose the best N (pre-score without paying for website checks) ----------------
    def select_best(self) -> None:
        self.unique_found = len(self.touched)
        max_results = self.params.max_results
        with session_scope(self.svc.factory) as s:
            ranked = []
            for bid in self.touched:
                b = s.get(Business, bid)
                if b is None or b.merged_into_id:
                    continue
                rescore(b, self.catalog)
                reachable = bool(b.phone_e164) or bool(b.socials)
                ranked.append((b.lead_score or 0, reachable, len(b.providers or []), b.id))
            ranked.sort(reverse=True)
            selected_ids = [r[3] for r in ranked[:max_results]]
            for bid in selected_ids:
                s.add(
                    JobBusiness(job_id=self.ctx.job_id, business_id=bid, is_new=self.touched[bid])
                )
        self.not_selected = max(0, len(ranked) - len(selected_ids))
        if self.not_selected:
            self.ctx.event(
                f"Znaleziono {self.unique_found} unikalnych firm; limit {max_results} – "
                f"wybrano najbardziej obiecujące, {self.not_selected} zapisano bez weryfikacji"
            )
        self.touched = {bid: self.touched[bid] for bid in selected_ids}

    # ---- verification, scoring, Brave --------------------------------------------------
    async def verify_and_score(self) -> None:
        params = self.params
        if params.verify and self.touched and not self.cancelled:
            self.ctx.update(phase="verification", current_provider="Weryfikacja stron")
            await _verify_phase(self.ctx, list(self.touched), params.force_refresh)
            self.cancelled = self.ctx.cancelled()
        self.ctx.update(phase="scoring", current_provider="Ocena leadów")
        with session_scope(self.svc.factory) as s:
            for bid in self.touched:
                b = s.get(Business, bid)
                if b is not None:
                    rescore(b, self.catalog)
        brave = params.verify and params.use_brave and self.svc.settings.brave_enabled
        if brave and not self.cancelled:
            await _brave_phase(self.ctx, list(self.touched), params.country)

    # ---- summary -----------------------------------------------------------------------
    def _metrics(self) -> dict:
        ids = list(self.touched)
        with session_scope(self.svc.factory) as s:
            businesses = s.scalars(select(Business).where(Business.id.in_(ids))).all()
            open_dups = (
                s.scalar(
                    select(func.count())
                    .select_from(DuplicateCandidate)
                    .where(
                        DuplicateCandidate.status == "open",
                        (DuplicateCandidate.a_id.in_(ids)) | (DuplicateCandidate.b_id.in_(ids)),
                    )
                )
                or 0
            )
            metrics = compute_metrics(
                businesses, self.catalog.scoring["actionable_min_score"], open_dups
            )
        metrics["new"] = sum(1 for v in self.touched.values() if v)
        metrics["duplicates_merged"] = self.ctx.counters["duplicates_merged"]
        metrics["limit_reached"] = self.limit_hit or self.not_selected > 0
        metrics["unique_found"] = self.unique_found
        metrics["not_selected"] = self.not_selected
        return metrics

    def _final_status(self) -> str:
        failed, done = self.ctx.counters["units_failed"], self.ctx.counters["units_done"]
        if self.cancelled:
            return JobStatus.CANCELLED
        if failed and done == 0 and self.plan:
            return JobStatus.FAILED
        if failed or self.limit_hit:
            # Unprocessed locations (failures or the safety cap) are never "completed".
            return JobStatus.PARTIAL
        return JobStatus.COMPLETED

    def finish(self) -> None:
        metrics = self._metrics()
        self.ctx.update(
            status=self._final_status(),
            summary=metrics,
            finished_at=datetime.now(UTC),
            phase=None,
            current_provider=None,
            current_location=None,
        )
        self.ctx.event(
            f"Zakończono: {metrics['discovered']} firm, {metrics['actionable_high']} leadów do "
            f"działania, {metrics['no_site_discovered']} bez odnalezionej strony, "
            f"{metrics['needs_review']} do weryfikacji"
        )


async def _run(ctx: _JobContext, params: JobParams) -> None:
    run = _DiscoveryRun(ctx, params)
    run.plan_units()
    await run.discover()
    run.select_best()
    await run.verify_and_score()
    run.finish()


async def _verify_phase(ctx: _JobContext, ids: list[str], force: bool) -> None:
    svc = ctx.svc
    cutoff = datetime.now(UTC) - timedelta(days=VERIFY_RECHECK_DAYS)
    inputs: dict[str, VerifyInput] = {}
    with session_scope(svc.factory) as s:
        for bid in ids:
            b = s.get(Business, bid)
            checked = b.website_checked_at
            if checked is not None and checked.tzinfo is None:
                checked = checked.replace(tzinfo=UTC)
            if (
                not force
                and checked
                and checked >= cutoff
                and b.website_status != WebsiteStatus.NOT_CHECKED
            ):
                continue
            inputs[bid] = verify_input_for(b, svc)
    ctx.counters["to_verify"] = len(inputs)
    ctx.update()
    if not inputs:
        ctx.event(
            "Weryfikacja stron: wszystkie firmy sprawdzone w ostatnich "
            f"{VERIFY_RECHECK_DAYS} dniach – pominięto"
        )
        return
    ctx.event(f"Weryfikacja stron: {len(inputs)} firm")
    sem = asyncio.Semaphore(svc.settings.verify_concurrency)

    async def one(bid: str, inp: VerifyInput) -> tuple[str, VerifyOutput | Exception]:
        async with sem:
            try:
                return bid, await svc.verifier.verify(inp)
            except Exception as e:  # noqa: BLE001
                return bid, e

    tasks = [asyncio.create_task(one(bid, inp)) for bid, inp in inputs.items()]
    done = 0
    try:
        for fut in asyncio.as_completed(tasks):
            bid, out = await fut
            done += 1
            if isinstance(out, Exception):
                ctx.counters["errors"] += 1
                ctx.event(f"Weryfikacja nie powiodła się dla jednej firmy: {out}", "warning")
            else:
                with session_scope(svc.factory) as s:
                    b = s.get(Business, bid)
                    apply_verification(s, b, out, svc.settings.strict_provider_storage)
            ctx.counters["verified"] = done
            if done % 10 == 0:
                ctx.update()
                if ctx.cancelled():
                    for t in tasks:
                        t.cancel()
                    break
    finally:
        await asyncio.gather(*tasks, return_exceptions=True)
    ctx.update()


async def _brave_phase(ctx: _JobContext, ids: list[str], country: str) -> None:
    svc = ctx.svc
    s_cfg = svc.settings
    cutoff = datetime.now(UTC) - timedelta(days=s_cfg.brave_recheck_days)
    with session_scope(svc.factory) as s:
        recent = set(
            s.scalars(
                select(VerificationAttempt.business_id).where(
                    VerificationAttempt.method == "brave_search",
                    VerificationAttempt.attempted_at >= cutoff,
                )
            )
        )
        cands = [
            b
            for b in s.scalars(select(Business).where(Business.id.in_(ids))).all()
            if b.website_status in NO_SITE
            and (b.lead_score or 0) >= s_cfg.brave_min_score
            and b.id not in recent
            and not b.is_chain
        ]
        cands.sort(key=lambda b: b.lead_score or 0, reverse=True)
        inputs = [(b.id, b.name, b.city, verify_input_for(b, svc)) for b in cands]
    budget_left = s_cfg.brave_monthly_quota - svc.usage.counts("brave")["month"]
    take = max(0, min(s_cfg.brave_max_per_job, budget_left))
    if not inputs:
        return
    if take == 0:
        ctx.event("Brave: wyczerpany miesięczny budżet – pominięto", "warning")
        return
    ctx.update(phase="search_verification", current_provider="Brave Search")
    ctx.event(f"Brave: sprawdzam {min(take, len(inputs))} najlepszych leadów bez strony")
    for bid, name, city, inp in inputs[:take]:
        if ctx.cancelled():
            break
        try:
            await brave_check_business(svc, bid, name, city, inp, country)
        except (BraveError, OSError) as e:
            ctx.event(f"Brave: {e} – przerywam etap wyszukiwania", "warning")
            break
        await asyncio.sleep(1.05)  # 1 req/s on the base plan
        ctx.counters["brave_checked"] += 1
        ctx.update()


async def brave_check_business(
    svc: Services, bid: str, name: str, city: str | None, inp: VerifyInput, country: str
) -> str:
    """One Brave search for one business; results are used transiently and discarded."""
    s_cfg = svc.settings
    key = s_cfg.brave_api_key.get_secret_value()
    try:
        urls = await brave_search_urls(
            svc.http, key, f'"{name}" {city or ""}'.strip(), country=country
        )
        svc.usage.record("brave")
    except (BraveError, OSError):
        svc.usage.record("brave", error=True)
        raise
    checks = await svc.verifier.verify_search_candidates(inp, urls)
    del urls  # transient only
    with session_scope(svc.factory) as s:
        b = s.get(Business, bid)
        s.add(VerificationAttempt(business_id=bid, method="brave_search", outcome_status=None))
        hit = next((c for c in checks if c.outcome == VERIFIED), None)
        if hit:
            out = classify(checks, inp, bool(b.socials), False, probe_ran=False, search_ran=True)
            out.evidence = list(b.website_evidence or []) + out.evidence[-1:]
            apply_verification(s, b, out, s_cfg.strict_provider_storage)
        elif not b.manual_verdict:
            b.absence_evidence_level = EvidenceLevel.SEARCH
            b.website_evidence = list(b.website_evidence or []) + [
                "Wyszukiwarka (Brave): brak oficjalnej strony w wynikach"
            ]
            for c in checks:
                # Rejected search results are not our confirmed observation: no URL kept.
                s.add(
                    WebsiteCheck(
                        business_id=bid,
                        method=c.method,
                        url=None,
                        outcome=c.outcome,
                        http_status=c.http_status,
                    )
                )
        rescore(b, svc.catalog)
        return b.website_status
