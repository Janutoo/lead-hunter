"""Common provider interface. Every discovery source yields provider-neutral RawPlace records."""

from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from typing import Protocol

from app.catalog.loader import Country, Industry, Location


class ProviderError(Exception):
    """Recoverable provider failure: the unit fails, the job continues."""


class ProviderUnavailableError(ProviderError):
    """Provider not configured or over budget."""


@dataclass
class SearchArea:
    location: Location
    radius_m: int

    @property
    def lat(self) -> float:
        return self.location.lat

    @property
    def lon(self) -> float:
        return self.location.lon


@dataclass
class RawPlace:
    provider: str
    provider_id: str
    name: str
    lat: float | None
    lon: float | None
    raw_categories: list[str] = field(default_factory=list)
    address: str | None = None
    postcode: str | None = None
    city: str | None = None
    phones: list[str] = field(default_factory=list)
    websites: list[str] = field(default_factory=list)
    socials: list[str] = field(default_factory=list)
    opening_hours: str | None = None
    brand: str | None = None
    confidence: float | None = None
    operating_status: str | None = None
    source_url: str | None = None
    license: str | None = None
    datasets: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class DiscoveryProvider(Protocol):
    name: str
    label: str
    license: str

    def supports(self, country: Country, industry: Industry) -> bool: ...

    def search(self, area: SearchArea, industry: Industry) -> AsyncIterator[RawPlace]: ...
