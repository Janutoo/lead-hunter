"""Command line interface: `uv run hunter <command>`.

hunter migrate
hunter discover --country PL --city Gdańsk --industry restaurants --max 100
hunter export --country PL --city Gdańsk --out gdansk.xlsx [--view all|best] [--min-score 70]
hunter stats [--job JOB_ID]
"""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from sqlalchemy import select

from app.catalog.loader import get_catalog
from app.db import get_sessionmaker, session_scope
from app.exports.writers import to_csv, to_xlsx
from app.leads_query import LeadFilters, build_query
from app.metrics import compute_metrics
from app.migrate import upgrade_db
from app.models import DiscoveryJob, JobEvent, JobUnit
from app.pipeline.runner import JobParams, create_job, run_job
from app.services import build_services


def _discover(args: argparse.Namespace) -> int:
    upgrade_db()
    catalog = get_catalog()
    country = args.country.upper()
    locations = [catalog.resolve_location(country, c).key for c in args.city]
    params = JobParams(
        country=country,
        locations=locations,
        industries=args.industry,
        max_results=args.max,
        radius_m=args.radius,
        providers=args.provider or None,
        verify=not args.no_verify,
        use_brave=not args.no_brave,
        force_refresh=args.force,
        smart=args.smart,
    )
    with session_scope() as s:
        job = create_job(s, params, catalog, kind="smart" if args.smart else "manual")
        job_id = job.id
    print(f"Zadanie {job_id} – start")

    async def go() -> None:
        svc = build_services()
        try:
            await run_job(job_id, svc)
        finally:
            await svc.aclose()

    asyncio.run(go())
    with session_scope() as s:
        job = s.get(DiscoveryJob, job_id)
        units = s.scalars(select(JobUnit).where(JobUnit.job_id == job_id)).all()
        events = s.scalars(
            select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.id)
        ).all()
        print(f"\nStatus: {job.status}")
        for u in units:
            print(
                f"  {u.location_key:16} {u.industry_key:22} {u.provider:9} {u.status:9} "
                f"found={u.found:4} new={u.new:4} {u.note or ''}"
            )
        print("\nLiczniki:", json.dumps(job.counters, ensure_ascii=False))
        print("Podsumowanie:", json.dumps(job.summary, ensure_ascii=False, indent=2))
        errors = [e for e in events if e.level != "info"]
        for e in errors:
            print(f"  [{e.level}] {e.message}")
    return 0 if job.status in ("completed", "partial") else 1


def _filters(args: argparse.Namespace) -> LeadFilters:
    catalog = get_catalog()
    cities = []
    if args.city:
        cities = [catalog.resolve_location(args.country.upper(), c).key for c in args.city]
    return LeadFilters(
        country=args.country.upper() if args.country else None,
        cities=cities,
        industries=args.industry or [],
        min_score=args.min_score,
        view=args.view,
        job_id=args.job,
        include_chains=bool(args.job),
    )


def _export(args: argparse.Namespace) -> int:
    catalog = get_catalog()
    factory = get_sessionmaker()
    with session_scope(factory) as s:
        rows = s.scalars(build_query(_filters(args))).all()
        out = Path(args.out)
        if out.suffix.lower() == ".csv":
            out.write_bytes(to_csv(rows, catalog))
        else:
            out.write_bytes(to_xlsx(rows, catalog))
    print(f"Zapisano {len(rows)} leadów do {out}")
    return 0


def _stats(args: argparse.Namespace) -> int:
    with session_scope() as s:
        if args.job:
            f = LeadFilters(job_id=args.job, view="all", include_chains=True)
        else:
            f = LeadFilters(
                view="all",
                include_chains=True,
                country=args.country.upper() if args.country else None,
            )
        rows = s.scalars(build_query(f)).all()
        print(json.dumps(compute_metrics(rows), ensure_ascii=False, indent=2))
        top = [b for b in rows if b.lead_score is not None][: args.top]
        for b in top:
            print(
                f"{b.lead_score:3} {b.website_status:24} {b.phone_e164 or '-':15} "
                f"{b.name[:40]:40} {b.website_url or next(iter(b.socials.values()), '')}"
            )
    return 0


def _rescore(_args: argparse.Namespace) -> int:
    """Recompute score, opportunity and display state for every lead (no network)."""
    from app.models import Business
    from app.pipeline.runner import rescore

    svc = build_services()
    n = 0
    with session_scope(svc.factory) as s:
        for b in s.scalars(select(Business).where(Business.merged_into_id.is_(None))):
            rescore(b, svc.catalog)
            n += 1
    asyncio.run(svc.aclose())
    print(f"Przeliczono {n} firm")
    return 0


def _reverify(args: argparse.Namespace) -> int:
    """Re-run website verification + scoring for existing leads (e.g. after rule changes)."""
    from app.models import Business, WebsiteCheck
    from app.pipeline.runner import apply_verification, rescore, verify_input_for

    async def go() -> None:
        svc = build_services()
        try:
            with session_scope(svc.factory) as s:
                q = select(Business).where(Business.merged_into_id.is_(None))
                if args.country:
                    q = q.where(Business.country_code == args.country.upper())
                if args.status:
                    q = q.where(Business.website_status.in_(args.status))
                if args.partial_only:
                    q = q.where(
                        Business.id.in_(
                            select(WebsiteCheck.business_id).where(
                                WebsiteCheck.outcome.in_(["partial", "likely"])
                            )
                        )
                    )
                ids = list(s.scalars(q.with_only_columns(Business.id)))
            print(f"Ponowna weryfikacja: {len(ids)} firm")
            changed = 0
            sem = asyncio.Semaphore(svc.settings.verify_concurrency)

            async def one(bid: str) -> None:
                nonlocal changed
                with session_scope(svc.factory) as s:
                    b = s.get(Business, bid)
                    inp, before = verify_input_for(b, svc), b.website_status
                async with sem:
                    out = await svc.verifier.verify(inp)
                with session_scope(svc.factory) as s:
                    b = s.get(Business, bid)
                    apply_verification(s, b, out, svc.settings.strict_provider_storage)
                    rescore(b, svc.catalog)
                    if out.status != before:
                        changed += 1
                        print(f"  {b.name[:40]:40} {before} -> {out.status} ({b.lead_score})")

            await asyncio.gather(*(one(b) for b in ids))
            print(f"Zmieniono status: {changed}")
        finally:
            await svc.aclose()

    asyncio.run(go())
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="hunter", description="Lead Hunter")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("migrate", help="Zastosuj migracje bazy danych")

    sub.add_parser("rescore", help="Przelicz wynik, szansę i stan strony wszystkich leadów")
    rv = sub.add_parser("reverify", help="Ponownie sprawdź strony istniejących leadów")
    rv.add_argument("--country")
    rv.add_argument("--status", action="append")
    rv.add_argument("--partial-only", action="store_true")

    d = sub.add_parser("discover", help="Uruchom wyszukiwanie leadów")
    d.add_argument("--country", required=True)
    d.add_argument("--city", action="append", default=[])
    d.add_argument("--industry", action="append", required=True)
    d.add_argument("--max", type=int, default=200)
    d.add_argument("--radius", type=int)
    d.add_argument("--provider", action="append")
    d.add_argument("--no-verify", action="store_true")
    d.add_argument("--no-brave", action="store_true")
    d.add_argument("--force", action="store_true")
    d.add_argument("--smart", action="store_true")

    for name in ("export", "stats"):
        e = sub.add_parser(name)
        e.add_argument("--country")
        e.add_argument("--city", action="append")
        e.add_argument("--industry", action="append")
        e.add_argument("--min-score", type=int)
        e.add_argument("--view", default="all", choices=["all", "best"])
        e.add_argument("--job")
        if name == "export":
            e.add_argument("--out", required=True)
        else:
            e.add_argument("--top", type=int, default=25)

    args = p.parse_args(argv)
    if args.cmd == "migrate":
        upgrade_db()
        print("Baza danych aktualna")
        return 0
    return {
        "discover": _discover,
        "export": _export,
        "stats": _stats,
        "reverify": _reverify,
        "rescore": _rescore,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
