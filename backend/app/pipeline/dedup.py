"""Duplicate detection. Conservative by design: uncertain pairs go to manual review, never merge.

Strong keys (shared phone, shared social profile, shared official domain) plus name similarity
merge; geographic proximity plus near-identical names merge; everything borderline becomes a
DuplicateCandidate for the user to decide.
"""

import math
from dataclasses import dataclass, field

from rapidfuzz import fuzz

MATCH = "match"
CANDIDATE = "candidate"
NONE = "none"


@dataclass
class MatchFacts:
    name_norm: str
    core: str
    lat: float | None
    lon: float | None
    phones: set[str] = field(default_factory=set)
    social_keys: set[str] = field(default_factory=set)
    domains: set[str] = field(default_factory=set)
    brand: str | None = None


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def name_similarity(a: MatchFacts, b: MatchFacts) -> tuple[float, float]:
    """(strict, loose) similarity on distinctive name cores, 0–100."""
    ca = a.core or a.name_norm
    cb = b.core or b.name_norm
    return fuzz.token_sort_ratio(ca, cb), fuzz.token_set_ratio(ca, cb)


def decide(a: MatchFacts, b: MatchFacts) -> tuple[str, float, str]:
    """Return (decision, score 0–1, reason in Polish)."""
    dist = None
    if None not in (a.lat, a.lon, b.lat, b.lon):
        dist = haversine_m(a.lat, a.lon, b.lat, b.lon)
    strict, loose = name_similarity(a, b)

    # Branches of the same chain are different businesses.
    if a.brand and b.brand and a.brand == b.brand and dist is not None and dist > 150:
        return NONE, 0.0, "ta sama marka, inna lokalizacja"

    near_enough = dist is None or dist <= 3000

    shared_phone = a.phones & b.phones
    if shared_phone and near_enough:
        if strict >= 60 or loose >= 90:
            return MATCH, 0.95, "wspólny numer telefonu i podobna nazwa"
        return CANDIDATE, 0.6, "wspólny numer telefonu, różne nazwy"

    shared_social = a.social_keys & b.social_keys
    if shared_social and near_enough:
        if strict >= 60 or loose >= 90:
            return MATCH, 0.95, "wspólny profil społecznościowy i podobna nazwa"
        return CANDIDATE, 0.6, "wspólny profil społecznościowy, różne nazwy"

    shared_domain = a.domains & b.domains
    if shared_domain and (dist is None or dist <= 2000):
        if loose >= 60:
            return MATCH, 0.9, "wspólna domena strony i podobna nazwa"
        return CANDIDATE, 0.55, "wspólna domena strony, różne nazwy"

    if dist is None:
        return NONE, 0.0, ""
    if dist <= 100 and strict >= 90:
        return MATCH, 0.85, f"ta sama nazwa w odległości {dist:.0f} m"
    ta, tb = set((a.core or a.name_norm).split()), set((b.core or b.name_norm).split())
    shorter = ta if len("".join(ta)) <= len("".join(tb)) else tb
    if dist <= 30 and ta and tb and (ta <= tb or tb <= ta) and len("".join(shorter)) >= 5:
        return MATCH, 0.8, f"nazwa zawiera się w drugiej, odległość {dist:.0f} m"
    if dist <= 100 and (75 <= strict < 90 or loose >= 95):
        return CANDIDATE, 0.5, f"podobna nazwa w odległości {dist:.0f} m"
    if 100 < dist <= 250 and strict >= 90:
        return CANDIDATE, 0.5, f"ta sama nazwa w odległości {dist:.0f} m"
    return NONE, 0.0, ""
