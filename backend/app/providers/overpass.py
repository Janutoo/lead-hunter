"""OpenStreetMap discovery via the Overpass API.

Etiquette (public instances are shared and not guaranteed): one query at a time, a minimum
interval between queries, an identifying User-Agent, a daily budget, a disk cache, and fallback
endpoints. Data: © OpenStreetMap contributors, ODbL 1.0.
"""

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import AsyncIterator
from pathlib import Path

import httpx

from app.catalog.loader import Country, Industry
from app.config import Settings
from app.pipeline.normalize import build_address, nfc
from app.providers.base import ProviderError, ProviderUnavailableError, RawPlace, SearchArea
from app.usage import UsageTracker

log = logging.getLogger(__name__)

_PHONE_TAGS = ("phone", "contact:phone", "contact:mobile", "mobile", "phone:mobile")
_WEB_TAGS = ("website", "contact:website", "url", "website:menu")
_SOCIAL_TAGS = {
    "contact:facebook": "facebook",
    "facebook": "facebook",
    "contact:instagram": "instagram",
    "instagram": "instagram",
    "contact:tiktok": "tiktok",
}

# Module-level gate: Overpass etiquette is per application, not per job.
_gate = asyncio.Lock()
_last_request_at = 0.0


def build_query(area: SearchArea, industry: Industry, timeout_s: int) -> str:
    around = f"around:{int(area.radius_m)},{area.lat:.6f},{area.lon:.6f}"
    parts = [f"nwr({around}){selector};" for selector in industry.osm]
    return f"[out:json][timeout:{timeout_s}];(" + "".join(parts) + ");out tags center;"


def element_to_raw(el: dict) -> RawPlace | None:
    from app.verification.urls import social_url_from_handle

    tags = el.get("tags") or {}
    name = tags.get("name") or tags.get("name:sq") or tags.get("name:pl") or tags.get("name:en")
    if not name:
        return None
    if el["type"] == "node":
        lat, lon = el.get("lat"), el.get("lon")
    else:
        center = el.get("center") or {}
        lat, lon = center.get("lat"), center.get("lon")
    phones = [tags[t] for t in _PHONE_TAGS if tags.get(t)]
    websites = [tags[t] for t in _WEB_TAGS if tags.get(t)]
    socials = []
    for tag, network in _SOCIAL_TAGS.items():
        if tags.get(tag):
            url = social_url_from_handle(network, tags[tag])
            if url:
                socials.append(url)
    categories = [
        f"{k}={tags[k]}"
        for k in ("amenity", "tourism", "shop", "craft", "office", "leisure", "cuisine")
        if tags.get(k)
    ]
    return RawPlace(
        provider="osm",
        provider_id=f"{el['type']}/{el['id']}",
        name=nfc(name),
        lat=lat,
        lon=lon,
        raw_categories=categories,
        address=build_address(tags.get("addr:street"), tags.get("addr:housenumber")),
        postcode=tags.get("addr:postcode"),
        city=tags.get("addr:city") or tags.get("addr:place"),
        phones=phones,
        websites=websites,
        socials=socials,
        opening_hours=tags.get("opening_hours"),
        brand=tags.get("brand") if (tags.get("brand") or tags.get("brand:wikidata")) else None,
        operating_status="closed"
        if tags.get("disused:amenity") or tags.get("abandoned") == "yes"
        else None,
        source_url=f"https://www.openstreetmap.org/{el['type']}/{el['id']}",
        license="ODbL-1.0 (© OpenStreetMap contributors)",
        datasets=["OpenStreetMap"],
    )


class OverpassProvider:
    name = "osm"
    label = "OpenStreetMap (Overpass)"
    license = "ODbL-1.0"

    def __init__(self, settings: Settings, usage: UsageTracker, client: httpx.AsyncClient):
        self.settings = settings
        self.usage = usage
        self.client = client
        self.cache_dir: Path = settings.data_dir / "cache" / "overpass"

    def supports(self, country: Country, industry: Industry) -> bool:  # noqa: ARG002
        return bool(industry.osm)

    # ---- cache -------------------------------------------------------------------------
    def _cache_path(self, query: str) -> Path:
        return self.cache_dir / (hashlib.sha256(query.encode()).hexdigest() + ".json")

    def _read_cache(self, query: str) -> dict | None:
        p = self._cache_path(query)
        if not p.exists():
            return None
        age_h = (time.time() - p.stat().st_mtime) / 3600
        if age_h > self.settings.overpass_cache_ttl_h:
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _write_cache(self, query: str, data: dict) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._cache_path(query).write_text(json.dumps(data), encoding="utf-8")

    # ---- network -----------------------------------------------------------------------
    async def _post(self, endpoint: str, query: str) -> dict:
        global _last_request_at
        async with _gate:
            wait = self.settings.overpass_min_interval_s - (time.monotonic() - _last_request_at)
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                resp = await self.client.post(
                    endpoint,
                    data={"data": query},
                    timeout=self.settings.overpass_timeout_s + 30,
                )
            finally:
                _last_request_at = time.monotonic()
        if resp.status_code in (429, 504):
            raise _RetryableError(f"HTTP {resp.status_code}")
        if resp.status_code >= 500:
            raise _RetryableError(f"HTTP {resp.status_code}")
        if resp.status_code != 200:
            raise ProviderError(f"Overpass HTTP {resp.status_code}: {resp.text[:200]}")
        try:
            data = resp.json()
        except ValueError as e:
            raise _RetryableError("Niepoprawna odpowiedź JSON") from e
        remark = data.get("remark") or ""
        if "runtime error" in remark.lower() or "timed out" in remark.lower():
            raise _RetryableError(f"Overpass: {remark[:200]}")
        return data

    async def fetch(self, query: str) -> tuple[dict, bool]:
        """Returns (data, from_cache)."""
        cached = self._read_cache(query)
        if cached is not None:
            return cached, True
        if not self.usage.within_budget(self.name, daily=self.settings.overpass_daily_budget):
            raise ProviderUnavailableError(
                f"Wyczerpany dzienny limit zapytań Overpass ({self.settings.overpass_daily_budget})"
            )
        errors: list[str] = []
        for endpoint in self.settings.overpass_endpoint_list:
            for attempt in range(3):
                try:
                    data = await self._post(endpoint, query)
                    self.usage.record(self.name)
                    self._write_cache(query, data)
                    return data, False
                except (_RetryableError, httpx.TransportError) as e:
                    self.usage.record(self.name, error=True)
                    msg = f"{endpoint.split('/')[2]}: {e or type(e).__name__}"
                    errors.append(msg)
                    log.warning("Overpass attempt failed (%s), attempt %d", msg, attempt + 1)
                    if attempt < 2:
                        await asyncio.sleep(30 if "429" in str(e) or "504" in str(e) else 8)
        raise ProviderError("Wszystkie serwery Overpass zawiodły: " + "; ".join(errors[-4:]))

    async def search(self, area: SearchArea, industry: Industry) -> AsyncIterator[RawPlace]:
        query = build_query(area, industry, self.settings.overpass_timeout_s)
        data, _ = await self.fetch(query)
        seen: set[str] = set()
        for el in data.get("elements", []):
            raw = element_to_raw(el)
            if raw is None or raw.provider_id in seen:
                continue
            seen.add(raw.provider_id)
            yield raw


class _RetryableError(Exception):
    pass
