"""Google Places API (New) – on-demand, live lookup only.

Storage rule (strict, see docs/compliance.md): only `place_id` may be stored. Every other value
returned here – names, addresses, coordinates, types, business status, Maps links, websiteUri,
phone numbers – is used in memory for the current request and discarded. Nothing from a response
is written to the database, logs or exports.

Two calls, each with the narrowest field mask:
- Text Search (New), Pro SKU: candidates for identity matching;
- Place Details (New), Enterprise SKU: websiteUri + phone of the ONE confirmed place.
"""

import re
from dataclasses import dataclass, field

import httpx
from rapidfuzz import fuzz

from app.pipeline.dedup import haversine_m
from app.pipeline.normalize import core_name, fold

TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"
TEXT_FIELDS = ",".join(
    f"places.{f}"
    for f in (
        "id",
        "displayName",
        "formattedAddress",
        "location",
        "types",
        "primaryType",
        "businessStatus",
        "googleMapsUri",
    )
)
DETAILS_FIELDS = "id,websiteUri,internationalPhoneNumber,googleMapsUri,businessStatus"

# Orientacyjne ceny (USD za 1000 zapytań po wyczerpaniu darmowego limitu miesięcznego).
SKU = {
    "google_text_pro": {"free": 5000, "usd_per_1000": 32.0, "label": "Text Search Pro"},
    "google_details_ent": {"free": 1000, "usd_per_1000": 20.0, "label": "Place Details Enterprise"},
}

# Industry group -> Google place types that are compatible with it.
_TYPE_GROUPS = {
    "hospitality": {
        "restaurant",
        "food",
        "bar",
        "cafe",
        "meal_takeaway",
        "meal_delivery",
        "bakery",
        "night_club",
        "lodging",
        "hotel",
        "guest_house",
        "hostel",
        "bed_and_breakfast",
        "resort_hotel",
        "motel",
        "campground",
        "tourist_attraction",
        "travel_agency",
        "pizza_restaurant",
        "seafood_restaurant",
        "fast_food_restaurant",
        "italian_restaurant",
        "mediterranean_restaurant",
        "coffee_shop",
        "pub",
        "wine_bar",
        "cottage",
        "inn",
        "point_of_interest",
        "establishment",
        "car_rental",
        "boat_tour_agency",
    },
    "local_services": {
        "general_contractor",
        "roofing_contractor",
        "electrician",
        "plumber",
        "painter",
        "moving_company",
        "car_repair",
        "car_wash",
        "beauty_salon",
        "hair_care",
        "hair_salon",
        "furniture_store",
        "home_goods_store",
        "hardware_store",
        "storage",
        "point_of_interest",
        "establishment",
        "locksmith",
        "laundry",
        "store",
        "home_improvement_store",
    },
}
_CONFLICT_TYPES = {
    "lodging",
    "restaurant",
    "store",
    "school",
    "church",
    "hospital",
    "bank",
    "atm",
    "gas_station",
    "pharmacy",
    "real_estate_agency",
    "local_government_office",
}


class GoogleError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _raise_for(resp: httpx.Response) -> None:
    if resp.status_code == 200:
        return
    if resp.status_code in (401, 403):
        raise GoogleError(
            "Google odrzucił klucz API (sprawdź uprawnienia Places API (New))", resp.status_code
        )
    if resp.status_code == 429:
        raise GoogleError("Przekroczony limit zapytań Google", 429)
    raise GoogleError(f"Google Places HTTP {resp.status_code}", resp.status_code)


async def text_search(
    client: httpx.AsyncClient,
    api_key: str,
    query: str,
    lat: float | None,
    lon: float | None,
    language: str = "pl",
) -> list[dict]:
    body: dict = {"textQuery": query, "pageSize": 5, "languageCode": language}
    if lat is not None and lon is not None:
        body["locationBias"] = {
            "circle": {"center": {"latitude": lat, "longitude": lon}, "radius": 1500.0}
        }
    resp = await client.post(
        TEXT_SEARCH_URL,
        json=body,
        headers={"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": TEXT_FIELDS},
        timeout=15,
    )
    _raise_for(resp)
    return resp.json().get("places") or []


async def place_details(
    client: httpx.AsyncClient, api_key: str, place_id: str, language: str = "pl"
) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_\-]{10,300}", place_id or ""):
        raise GoogleError("Niepoprawny identyfikator miejsca Google")
    resp = await client.get(
        DETAILS_URL.format(place_id=place_id),
        params={"languageCode": language},
        headers={"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": DETAILS_FIELDS},
        timeout=15,
    )
    _raise_for(resp)
    return resp.json()


@dataclass
class Candidate:
    """One Text Search result, scored. Transient: never persisted (place_id excepted)."""

    place_id: str
    name: str
    address: str | None
    maps_url: str | None
    business_status: str | None
    types: list[str]
    distance_m: float | None
    name_similarity: int
    score: float
    type_conflict: bool
    reasons: list[str] = field(default_factory=list)

    def public(self) -> dict:
        return {
            "place_id": self.place_id,
            "name": self.name,
            "address": self.address,
            "maps_url": self.maps_url,
            "business_status": self.business_status,
            "distance_m": round(self.distance_m) if self.distance_m is not None else None,
            "name_similarity": self.name_similarity,
            "score": round(self.score),
            "type_conflict": self.type_conflict,
            "reasons": self.reasons,
        }


@dataclass
class MatchResult:
    decision: str  # confident | ambiguous | none
    best: Candidate | None
    candidates: list[Candidate]


def _street_tokens(text: str | None) -> set[str]:
    return {
        t
        for t in re.findall(r"[a-z]{4,}", fold(text or ""))
        if t not in {"rruga", "ulica", "street", "albania", "shqiperi", "polska", "poland"}
    }


def match_place(
    places: list[dict],
    name: str,
    lat: float | None,
    lon: float | None,
    group: str | None,
    address: str | None = None,
    generic: bool = False,
) -> MatchResult:
    """Identity matching of Text Search results to our lead. Pure and unit-tested.

    confident: strong name + location agreement, clear margin over the runner-up, no type
    conflict. ambiguous: plausible candidates the user must choose from. none: nothing plausible.
    """
    ours = core_name(name)
    compatible = _TYPE_GROUPS.get(group or "", set())
    scored: list[Candidate] = []
    for p in places:
        pname = (p.get("displayName") or {}).get("text") or ""
        theirs = core_name(pname)
        sim = max(fuzz.token_set_ratio(ours, theirs), fuzz.token_sort_ratio(ours, theirs))
        # "Luna" vs "Luna Travel": a subset match on a one-word name is not identity.
        if len(ours.split()) == 1 and len(theirs.split()) > 1 and ours != theirs:
            sim = min(sim, fuzz.ratio(ours, theirs))
        loc = p.get("location") or {}
        dist = None
        if lat is not None and lon is not None and loc.get("latitude") is not None:
            dist = haversine_m(lat, lon, loc["latitude"], loc["longitude"])
        types = list(p.get("types") or [])
        type_conflict = (
            bool(compatible)
            and bool(types)
            and not (set(types) & compatible)
            and bool(set(types) & _CONFLICT_TYPES)
        )
        reasons: list[str] = []
        score = float(sim)
        if dist is None:
            score -= 15
            reasons.append("brak współrzędnych do porównania")
        elif dist <= 150:
            score += 10
            reasons.append(f"{round(dist)} m od lokalizacji leada")
        elif dist <= 400:
            reasons.append(f"{round(dist)} m od lokalizacji leada")
        elif dist <= 800:
            score -= 15
            reasons.append(f"daleko: {round(dist)} m")
        else:
            score -= 60
            reasons.append(f"za daleko: {round(dist)} m")
        if type_conflict:
            score -= 30
            reasons.append("inny rodzaj działalności")
        street = _street_tokens(address) & _street_tokens(p.get("formattedAddress"))
        if street:
            score += 5
            reasons.append("zgodna ulica")
        if generic:
            score -= 10
            reasons.append("nazwa ogólna – wymaga potwierdzenia")
        if p.get("businessStatus") == "CLOSED_PERMANENTLY":
            reasons.append("Google: zamknięte na stałe")
        scored.append(
            Candidate(
                place_id=p.get("id") or "",
                name=pname,
                address=p.get("formattedAddress"),
                maps_url=p.get("googleMapsUri"),
                business_status=p.get("businessStatus"),
                types=types,
                distance_m=dist,
                name_similarity=round(sim),
                score=score,
                type_conflict=type_conflict,
                reasons=reasons,
            )
        )
    scored = [c for c in scored if c.place_id]
    scored.sort(key=lambda c: c.score, reverse=True)
    plausible = [
        c
        for c in scored
        if c.score >= 60
        and c.name_similarity >= 70
        and (c.distance_m is None or c.distance_m <= 800)
    ]
    if not plausible:
        return MatchResult("none", None, scored[:5])
    best = plausible[0]
    runner_up = plausible[1].score if len(plausible) > 1 else 0.0
    confident = (
        best.score >= 90
        and best.score - runner_up >= 15
        and not best.type_conflict
        and best.distance_m is not None
        and best.distance_m <= 400
    )
    return MatchResult("confident" if confident else "ambiguous", best, plausible[:5])
