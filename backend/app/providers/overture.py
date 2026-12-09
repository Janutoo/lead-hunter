"""Overture Maps Places discovery.

Pattern: for each searched location, download that area's places once from the public S3
GeoParquet release into a small local parquet file (DuckDB, bbox predicate pushdown), then
answer searches locally in milliseconds. Extracts refresh when a newer monthly release exists.
Licenses are per source (CDLA-Permissive-2.0 / Apache-2.0); attribution required.
"""

import asyncio
import json
import logging
import math
import re
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.catalog.loader import Country, Industry, Location
from app.config import Settings
from app.db import session_scope
from app.models import OvertureExtract
from app.pipeline.normalize import nfc
from app.providers.base import ProviderError, RawPlace, SearchArea

log = logging.getLogger(__name__)

STAC_URL = "https://stac.overturemaps.org/catalog.json"
S3_PATH = "s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*"
_EXTRACT_MARGIN_M = 1500
_sync_lock = asyncio.Lock()
_release_cache: tuple[float, str] | None = None


def _bbox(lat: float, lon: float, radius_m: float) -> tuple[float, float, float, float]:
    dlat = radius_m / 111_320
    dlon = radius_m / (111_320 * max(math.cos(math.radians(lat)), 0.01))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


def _connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.sql(
        "INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET s3_region='us-west-2';"
    )
    return con


def _sync_extract(release: str, lat: float, lon: float, radius_m: int, out: Path) -> int:
    x0, y0, x1, y1 = _bbox(lat, lon, radius_m + _EXTRACT_MARGIN_M)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.parquet")
    con = _connect()
    try:
        con.sql(
            f"""
            COPY (
              SELECT id, names.primary AS name, confidence, websites, phones, socials,
                     brand, addresses, sources, operating_status, basic_category, taxonomy,
                     ST_X(geometry) AS lon, ST_Y(geometry) AS lat
              FROM read_parquet('{S3_PATH.format(release=release)}')
              WHERE bbox.xmin BETWEEN {x0} AND {x1} AND bbox.ymin BETWEEN {y0} AND {y1}
            ) TO '{tmp}' (FORMAT parquet)
            """
        )
        rows = con.sql(f"SELECT count(*) FROM '{tmp}'").fetchone()[0]
    finally:
        con.close()
    tmp.replace(out)
    return rows


def _query_extract(
    path: Path, lat: float, lon: float, radius_m: int, tokens: list[str], min_conf: float
) -> list[dict]:
    con = duckdb.connect()
    try:
        tok = "[" + ",".join("'" + t.replace("'", "") + "'" for t in tokens) + "]"
        sql = f"""
        SELECT id, name, confidence, websites, phones, socials, brand, addresses, sources,
               operating_status, basic_category, taxonomy, lat, lon
        FROM '{path}'
        WHERE name IS NOT NULL
          AND coalesce(confidence, 0) >= {float(min_conf)}
          AND coalesce(operating_status, 'open') <> 'permanently_closed'
          AND (list_has_any(coalesce(taxonomy.hierarchy, []), {tok})
               OR basic_category IN (SELECT unnest({tok}))
               OR taxonomy.primary IN (SELECT unnest({tok})))
          AND 6371000 * 2 * asin(sqrt(pow(sin(radians(lat - {lat}) / 2), 2)
              + cos(radians({lat})) * cos(radians(lat))
              * pow(sin(radians(lon - {lon}) / 2), 2))) <= {int(radius_m)}
        """
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]
    finally:
        con.close()


def row_to_raw(row: dict) -> RawPlace:
    addr = (row.get("addresses") or [None])[0] or {}
    brand = row.get("brand") or {}
    brand_name = None
    if brand:
        brand_name = ((brand.get("names") or {}).get("primary")) or None
        if not brand_name and brand.get("wikidata"):
            brand_name = brand["wikidata"]
    sources = row.get("sources") or []
    datasets = sorted({s.get("dataset") for s in sources if s.get("dataset")})
    licenses = sorted({s.get("license") for s in sources if s.get("license")})
    tax = row.get("taxonomy") or {}
    cats = [c for c in [row.get("basic_category"), tax.get("primary")] if c]
    return RawPlace(
        provider="overture",
        provider_id=row["id"],
        name=nfc(row["name"]),
        lat=row.get("lat"),
        lon=row.get("lon"),
        raw_categories=list(dict.fromkeys(cats)),
        address=nfc(addr["freeform"]) if addr.get("freeform") else None,
        postcode=addr.get("postcode"),
        city=addr.get("locality"),
        phones=list(row.get("phones") or []),
        websites=list(row.get("websites") or []),
        socials=list(row.get("socials") or []),
        brand=brand_name,
        confidence=row.get("confidence"),
        operating_status=row.get("operating_status"),
        source_url=None,
        license="Overture Maps: " + (", ".join(licenses) if licenses else "CDLA-Permissive-2.0"),
        datasets=datasets,
    )


class OvertureProvider:
    name = "overture"
    label = "Overture Maps Places"
    license = "CDLA-Permissive-2.0 / Apache-2.0"

    def __init__(
        self, settings: Settings, factory: sessionmaker[Session], client: httpx.AsyncClient
    ):
        self.settings = settings
        self.factory = factory
        self.client = client
        self.base_dir = settings.data_dir / "overture"

    def supports(self, country: Country, industry: Industry) -> bool:  # noqa: ARG002
        return self.settings.overture_enabled and bool(industry.overture)

    async def latest_release(self) -> str:
        global _release_cache
        if self.settings.overture_release:
            return self.settings.overture_release
        if _release_cache and time.time() - _release_cache[0] < 6 * 3600:
            return _release_cache[1]
        resp = await self.client.get(STAC_URL, timeout=20)
        resp.raise_for_status()
        release = resp.json()["latest"]
        _release_cache = (time.time(), release)
        return release

    def _existing(self, location_key: str) -> OvertureExtract | None:
        with session_scope(self.factory) as s:
            return s.scalar(
                select(OvertureExtract).where(OvertureExtract.location_key == location_key)
            )

    async def ensure_extract(
        self, location: Location, radius_m: int, progress=None
    ) -> OvertureExtract:
        """Make sure a local extract covering (location, radius) exists and is reasonably fresh."""
        async with _sync_lock:
            existing = self._existing(location.key)
            try:
                release = await self.latest_release()
            except (httpx.HTTPError, KeyError, ValueError) as e:
                if existing and Path(existing.path).exists():
                    log.warning("Overture STAC unavailable (%s); using cached extract", e)
                    return existing
                raise ProviderError(f"Nie można ustalić wydania Overture: {e}") from e

            fresh = (
                existing is not None
                and Path(existing.path).exists()
                and existing.radius_m >= radius_m
                and (
                    existing.release == release
                    or existing.synced_at.replace(tzinfo=existing.synced_at.tzinfo or UTC)
                    > datetime.now(UTC) - timedelta(days=self.settings.overture_refresh_days)
                )
            )
            if fresh:
                return existing

            sync_radius = max(radius_m, location.radius_m)
            out = self.base_dir / release / f"{location.key}.parquet"
            if progress:
                progress(f"Pobieranie danych Overture ({release}) dla: {location.name}")
            started = time.monotonic()
            try:
                rows = await asyncio.to_thread(
                    _sync_extract, release, location.lat, location.lon, sync_radius, out
                )
            except duckdb.Error as e:
                if existing and Path(existing.path).exists():
                    log.warning("Overture sync failed (%s); using older extract", e)
                    return existing
                raise ProviderError(f"Synchronizacja Overture nie powiodła się: {e}") from e
            log.info(
                "Overture extract %s: %d rows in %.0fs",
                location.key,
                rows,
                time.monotonic() - started,
            )
            with session_scope(self.factory) as s:
                row = s.scalar(
                    select(OvertureExtract).where(OvertureExtract.location_key == location.key)
                )
                if row is None:
                    row = OvertureExtract(location_key=location.key)
                    s.add(row)
                row.release = release
                row.radius_m = sync_radius
                row.path = str(out)
                row.rows = rows
                row.synced_at = datetime.now(UTC)
                s.flush()
                s.expunge(row)
            return row

    async def search(
        self, area: SearchArea, industry: Industry, progress=None
    ) -> AsyncIterator[RawPlace]:
        extract = await self.ensure_extract(area.location, area.radius_m, progress)
        rows = await asyncio.to_thread(
            _query_extract,
            Path(extract.path),
            area.lat,
            area.lon,
            area.radius_m,
            industry.overture,
            self.settings.overture_min_confidence,
        )
        name_re = re.compile(industry.name_regex) if industry.name_regex else None
        for row in rows:
            raw = row_to_raw(row)
            if name_re and not name_re.search(raw.name):
                continue
            yield raw


def describe_extracts(factory: sessionmaker[Session]) -> list[dict]:
    with session_scope(factory) as s:
        rows = s.scalars(select(OvertureExtract)).all()
        return [
            json.loads(
                json.dumps(
                    {
                        "location_key": r.location_key,
                        "release": r.release,
                        "radius_m": r.radius_m,
                        "rows": r.rows,
                        "synced_at": r.synced_at.replace(tzinfo=UTC).isoformat(),  # stored as UTC
                    }
                )
            )
            for r in rows
        ]
