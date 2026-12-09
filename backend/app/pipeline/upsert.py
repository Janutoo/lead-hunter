"""Ingest RawPlace records: dedup against existing businesses and rebuild the merged view.

User-owned fields (lead_status, notes, status_changed_at) are never written here, so repeated
scans cannot reset manual work.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import quote_plus

from sqlalchemy import and_, delete, select
from sqlalchemy.orm import Session

from app.catalog.loader import Country, Industry, Location
from app.models import (
    Business,
    BusinessKey,
    BusinessSource,
    DuplicateCandidate,
    SuppressedSource,
)
from app.phone import parse_phones
from app.pipeline.chains import detect_chain
from app.pipeline.dedup import CANDIDATE, MATCH, MatchFacts, decide
from app.pipeline.normalize import core_name, normalize_name, register_place_words
from app.providers.base import RawPlace
from app.verification.urls import UrlClassifier, canonicalize_url, dedup_key_for_social

PROVIDER_PRIORITY = {"osm": 0, "overture": 1}
_GEO_DLAT = 0.0025  # ≈ 280 m
_GEO_DLON = 0.0035


@dataclass
class IngestContext:
    country: Country
    location: Location
    industry: Industry
    classifier: UrlClassifier

    def __post_init__(self) -> None:
        register_place_words(
            [
                self.location.name,
                self.location.ascii_name,
                self.country.name_local,
                self.country.name_pl,
            ]
        )


@dataclass
class IngestResult:
    business_id: str | None
    outcome: str  # new | updated | merged | suppressed | skipped
    candidates: list[str] = field(default_factory=list)
    reason: str = ""


def maps_search_url(name: str, city: str | None, place_id: str | None = None) -> str:
    query = quote_plus(f"{name} {city or ''}".strip())
    url = f"https://www.google.com/maps/search/?api=1&query={query}"
    if place_id:
        url += f"&query_place_id={quote_plus(place_id)}"
    return url


def _classified_urls(raw: dict, classifier: UrlClassifier) -> list[dict]:
    out: list[dict] = []
    for value in list(raw.get("websites") or []) + list(raw.get("socials") or []):
        url = canonicalize_url(value)
        if not url:
            continue
        c = classifier.classify(url)
        out.append(
            {
                "url": url,
                "host": c.host,
                "kind": c.kind,
                "free_builder": c.free_builder,
                "network": c.social_network,
                "source": raw["provider"],
            }
        )
    return out


def facts_from_raw(raw: dict, region: str, classifier: UrlClassifier) -> MatchFacts:
    urls = _classified_urls(raw, classifier)
    return MatchFacts(
        name_norm=normalize_name(raw["name"]),
        core=core_name(raw["name"]),
        lat=raw.get("lat"),
        lon=raw.get("lon"),
        phones={p.e164 for p in parse_phones(raw.get("phones") or [], region)},
        social_keys={
            k for u in urls if u["kind"] == "social" and (k := dedup_key_for_social(u["url"]))
        },
        domains={u["host"] for u in urls if u["kind"] == "official"},
        brand=raw.get("brand"),
    )


def facts_from_business(b: Business) -> MatchFacts:
    return MatchFacts(
        name_norm=b.name_normalized,
        core=core_name(b.name),
        lat=b.lat,
        lon=b.lon,
        phones={p["e164"] for p in b.phones or []},
        social_keys={
            k
            for u in b.urls or []
            if u["kind"] == "social" and (k := dedup_key_for_social(u["url"]))
        },
        domains={u["host"] for u in b.urls or [] if u["kind"] == "official"},
        brand=b.brand,
    )


def _merge_phones(b: Business, datas: list[dict], region: str, fs: dict[str, str]) -> None:
    phones: dict[str, dict] = {}
    for d in datas:
        for p in parse_phones(d.get("phones") or [], region):
            phones.setdefault(p.e164, {**p.to_dict(), "source": d["provider"]})
    b.phones = list(phones.values())
    mobile = [p for p in b.phones if p["type"] in ("mobile", "fixed_or_mobile")]
    primary = (mobile or b.phones or [None])[0]
    b.phone_e164 = primary["e164"] if primary else None
    if primary:
        fs["phone"] = primary["source"]


def _merge_urls(b: Business, datas: list[dict], classifier: UrlClassifier) -> None:
    urls: dict[str, dict] = {}
    for d in datas:
        for u in _classified_urls(d, classifier):
            urls.setdefault(u["url"], u)
    b.urls = list(urls.values())
    socials: dict[str, str] = {}
    for u in b.urls:
        if u["kind"] == "social" and u["network"]:
            socials.setdefault(u["network"], u["url"])
    b.socials = socials


def _merge_brand(b: Business, datas: list[dict], classifier: UrlClassifier) -> None:
    brands = [d.get("brand") for d in datas if d.get("brand")]
    chain = None if brands else detect_chain(b.name, b.urls, classifier.domains)
    b.brand = brands[0] if brands else (chain.title() if chain else None)
    b.is_chain = bool(brands) or bool(chain)


def _merge_status(b: Business, datas: list[dict]) -> None:
    confs = [d["confidence"] for d in datas if d.get("confidence") is not None]
    b.overture_confidence = max(confs) if confs else None
    statuses = [d.get("operating_status") for d in datas if d.get("operating_status")]
    if any(s in ("closed", "permanently_closed") for s in statuses):
        b.operating_status = "closed"
    else:
        b.operating_status = statuses[0] if statuses else None


def rebuild_business(b: Business, sources: list[BusinessSource], ctx: IngestContext) -> None:
    """Recompute provider-derived fields from all sources (deterministic, provenance-tracked).

    For single-valued fields the highest-priority provider that has a value wins, and
    `field_sources` records which one it was. Lists (phones, URLs, categories) are merged.
    """
    datas = [s.data for s in sorted(sources, key=lambda s: PROVIDER_PRIORITY.get(s.provider, 9))]
    fs: dict[str, str] = {}

    def first(key: str):
        for d in datas:
            if d.get(key):
                fs[key] = d["provider"]
                return d[key]
        return None

    b.name = first("name") or b.name
    b.name_normalized = normalize_name(b.name)
    located = next(
        (d for d in datas if d.get("lat") is not None and d.get("lon") is not None), None
    )
    if located:
        b.lat, b.lon = located["lat"], located["lon"]
        fs["coordinates"] = located["provider"]
    b.address = first("address")
    b.postcode = first("postcode")
    b.opening_hours = first("opening_hours")
    _merge_phones(b, datas, ctx.country.phone_region, fs)
    _merge_urls(b, datas, ctx.classifier)
    _merge_brand(b, datas, ctx.classifier)
    b.categories = list(dict.fromkeys(c for d in datas for c in d.get("raw_categories") or []))
    b.providers = sorted({d["provider"] for d in datas}, key=lambda p: PROVIDER_PRIORITY.get(p, 9))
    _merge_status(b, datas)
    osm_url = next((d["source_url"] for d in datas if d.get("source_url")), None)
    b.source_url = osm_url or b.socials.get("facebook") or b.socials.get("instagram")
    b.maps_url = maps_search_url(b.name, b.city, b.google_place_id)
    b.field_sources = fs
    b.last_seen_at = datetime.now(UTC)


def _sync_keys(session: Session, b: Business) -> None:
    facts = facts_from_business(b)
    wanted = (
        {("phone", v) for v in facts.phones}
        | {("social", v) for v in facts.social_keys}
        | {("domain", v) for v in facts.domains}
    )
    existing = {
        (k.kind, k.value): k
        for k in session.scalars(select(BusinessKey).where(BusinessKey.business_id == b.id))
    }
    for key, row in existing.items():
        if key not in wanted:
            session.delete(row)
    for kind, value in wanted - set(existing):
        session.add(BusinessKey(business_id=b.id, kind=kind, value=value))


def _candidate_businesses(session: Session, facts: MatchFacts, country: str) -> list[Business]:
    ids: set[str] = set()
    keys = (
        [("phone", v) for v in facts.phones]
        + [("social", v) for v in facts.social_keys]
        + [("domain", v) for v in facts.domains]
    )
    for kind, value in keys:
        ids.update(
            session.scalars(
                select(BusinessKey.business_id).where(
                    BusinessKey.kind == kind, BusinessKey.value == value
                )
            )
        )
    if facts.lat is not None and facts.lon is not None:
        ids.update(
            session.scalars(
                select(Business.id).where(
                    and_(
                        Business.country_code == country,
                        Business.lat.between(facts.lat - _GEO_DLAT, facts.lat + _GEO_DLAT),
                        Business.lon.between(facts.lon - _GEO_DLON, facts.lon + _GEO_DLON),
                    )
                )
            )
        )
    if not ids:
        return []
    return list(
        session.scalars(
            select(Business).where(Business.id.in_(ids), Business.merged_into_id.is_(None))
        )
    )


def _record_candidate(session: Session, a: str, b: str, score: float, reason: str) -> None:
    lo, hi = sorted((a, b))
    exists = session.scalar(
        select(DuplicateCandidate).where(
            DuplicateCandidate.a_id == lo, DuplicateCandidate.b_id == hi
        )
    )
    if exists is None:
        session.add(DuplicateCandidate(a_id=lo, b_id=hi, score=score, reason=reason))


def ingest(session: Session, raw: RawPlace, ctx: IngestContext) -> IngestResult:
    data = raw.to_dict()
    suppressed = session.scalar(
        select(SuppressedSource).where(
            SuppressedSource.provider == raw.provider,
            SuppressedSource.provider_id == raw.provider_id,
        )
    )
    if suppressed:
        return IngestResult(None, "suppressed")
    if raw.operating_status in ("closed", "permanently_closed"):
        return IngestResult(None, "skipped", reason="zamknięta")

    source = session.scalar(
        select(BusinessSource).where(
            BusinessSource.provider == raw.provider,
            BusinessSource.provider_id == raw.provider_id,
        )
    )
    now = datetime.now(UTC)
    if source is not None:
        source.data = data
        source.name = raw.name
        source.fetched_at = now
        b = session.get(Business, source.business_id)
        if b.merged_into_id:
            b = session.get(Business, b.merged_into_id)
        _add_industry(b, ctx)
        rebuild_business(b, b.sources, ctx)
        _sync_keys(session, b)
        return IngestResult(b.id, "updated")

    facts = facts_from_raw(data, ctx.country.phone_region, ctx.classifier)
    best: tuple[float, Business, str] | None = None
    candidates: list[tuple[Business, float, str]] = []
    for cand in _candidate_businesses(session, facts, ctx.country.code):
        decision, score, reason = decide(facts, facts_from_business(cand))
        if decision == MATCH and (best is None or score > best[0]):
            best = (score, cand, reason)
        elif decision == CANDIDATE:
            candidates.append((cand, score, reason))

    if best is not None:
        _, b, reason = best
        b.sources.append(
            BusinessSource(
                provider=raw.provider,
                provider_id=raw.provider_id,
                name=raw.name,
                data=data,
                license=raw.license,
            )
        )
        session.flush()
        _add_industry(b, ctx)
        rebuild_business(b, b.sources, ctx)
        _sync_keys(session, b)
        return IngestResult(b.id, "merged", reason=reason)

    b = Business(
        name=raw.name,
        name_normalized=normalize_name(raw.name),
        country_code=ctx.country.code,
        region=ctx.location.region,
        city=ctx.location.name,
        location_key=ctx.location.key,
        category_key=ctx.industry.key,
        industry_keys=[ctx.industry.key],
        first_seen_at=now,
    )
    b.sources = [
        BusinessSource(
            provider=raw.provider,
            provider_id=raw.provider_id,
            name=raw.name,
            data=data,
            license=raw.license,
        )
    ]
    session.add(b)
    session.flush()
    rebuild_business(b, b.sources, ctx)
    _sync_keys(session, b)
    for cand, score, reason in candidates:
        _record_candidate(session, b.id, cand.id, score, reason)
    return IngestResult(b.id, "new", candidates=[c.id for c, _, _ in candidates])


def _add_industry(b: Business, ctx: IngestContext) -> None:
    if ctx.industry.key not in (b.industry_keys or []):
        b.industry_keys = [*(b.industry_keys or []), ctx.industry.key]
    if not b.category_key:
        b.category_key = ctx.industry.key


def delete_business(session: Session, business_id: str, suppress: bool = True) -> None:
    b = session.get(Business, business_id)
    if b is None:
        return
    if suppress:
        for s in b.sources:
            session.add(SuppressedSource(provider=s.provider, provider_id=s.provider_id))
    session.execute(delete(Business).where(Business.id == business_id))
