"""Loads the YAML catalog (countries, locations, industries, domains, scoring).

Everything country- or industry-specific lives in YAML so new markets need no code changes.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

CATALOG_DIR = Path(__file__).resolve().parent


class Country(BaseModel):
    code: str
    name_pl: str
    name_en: str = ""
    name_local: str
    phone_region: str
    message_languages: list[str]
    tlds: list[str]
    legal_note: str | None = None
    enabled: bool = True


class Location(BaseModel):
    key: str
    country: str
    name: str
    ascii_name: str
    aliases: list[str] = Field(default_factory=list)
    region: str | None = None
    lat: float
    lon: float
    radius_m: int = 3000
    tourism_weight: float = 0.5
    market_weight: float = 0.5
    priority: bool = False
    smart_order: int = 100


class Industry(BaseModel):
    key: str
    group: str
    group_label_pl: str
    group_label_en: str = ""
    label_pl: str
    label_en: str = ""
    value_weight: float = 0.7
    osm: list[str] = Field(default_factory=list)
    overture: list[str] = Field(default_factory=list)
    name_regex: str | None = None
    approximate: bool = False
    note: str | None = None
    note_en: str | None = None


class DomainLists(BaseModel):
    social: list[str]
    directory: list[str]
    free_builders: list[str]
    placeholder_markers: list[str]
    spam_markers: list[str] = Field(default_factory=list)
    chain_name_markers: list[str] = Field(default_factory=list)
    chain_domains: list[str] = Field(default_factory=list)
    generic_names: list[str] = Field(default_factory=list)


class Catalog(BaseModel):
    countries: dict[str, Country]
    locations: dict[str, Location]
    industries: dict[str, Industry]
    domains: DomainLists
    scoring: dict[str, Any]

    def locations_for(self, country: str) -> list[Location]:
        return sorted(
            (loc for loc in self.locations.values() if loc.country == country),
            key=lambda loc: loc.smart_order,
        )

    def location(self, key: str) -> Location:
        try:
            return self.locations[key]
        except KeyError as e:
            raise KeyError(f"Nieznana lokalizacja: {key}") from e

    def industry(self, key: str) -> Industry:
        try:
            return self.industries[key]
        except KeyError as e:
            raise KeyError(f"Nieznana branża: {key}") from e

    def resolve_location(self, country: str, name_or_key: str) -> Location:
        """Accepts a key (pl-krakow), a display name (Kraków) or an ASCII name (Krakow)."""
        needle = name_or_key.strip().casefold()
        for loc in self.locations_for(country):
            if needle in (loc.key, loc.name.casefold(), loc.ascii_name.casefold()):
                return loc
        raise KeyError(f"Nieznana miejscowość w {country}: {name_or_key}")


def _load_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_catalog(directory: Path = CATALOG_DIR, extra_dirs: tuple[Path, ...] = ()) -> Catalog:
    """Load the catalog. `extra_dirs` may add countries.yaml / locations/*.yaml (e.g. tests)."""
    countries: dict[str, Country] = {}
    for d in (directory, *extra_dirs):
        if (d / "countries.yaml").exists():
            for code, data in (_load_yaml(d / "countries.yaml") or {}).items():
                countries[code] = Country(code=code, **data)
    locations: dict[str, Location] = {}
    location_files = [
        p for d in (directory, *extra_dirs) for p in sorted((d / "locations").glob("*.yaml"))
    ]
    for path in location_files:
        doc = _load_yaml(path)
        for item in doc["locations"]:
            loc = Location(country=doc["country"], **item)
            if loc.key in locations:
                raise ValueError(f"Duplikat lokalizacji {loc.key}")
            locations[loc.key] = loc
    industries: dict[str, Industry] = {}
    for group_key, group in _load_yaml(directory / "industries.yaml").items():
        for key, item in group["industries"].items():
            industries[key] = Industry(
                key=key,
                group=group_key,
                group_label_pl=group["label_pl"],
                group_label_en=group.get("label_en", ""),
                **item,
            )
    generic = directory / "generic_names.yaml"
    domains = DomainLists(
        **_load_yaml(directory / "domains.yaml"),
        generic_names=(_load_yaml(generic) or {}).get("names", []) if generic.exists() else [],
    )
    scoring = _load_yaml(directory / "scoring.yaml")
    for loc in locations.values():
        if loc.country not in countries:
            raise ValueError(f"Lokalizacja {loc.key} wskazuje nieznany kraj {loc.country}")
    return Catalog(
        countries=countries,
        locations=locations,
        industries=industries,
        domains=domains,
        scoring=scoring,
    )


@lru_cache
def get_catalog() -> Catalog:
    # CATALOG_EXTRA_DIR adds your own countries/locations without editing the bundled files.
    extra = os.environ.get("CATALOG_EXTRA_DIR")
    return load_catalog(extra_dirs=(Path(extra),) if extra else ())
