"""Transparent, additive lead scoring (0–100) with Polish explanations.

Only facts we actually hold are scored. Unknowns (e.g. reviews) are named as unknown,
never treated as zero and never as positive.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.catalog.loader import Industry, Location
from app.models import Business, WebsiteStatus
from app.verification.engine import review_reason
from app.verification.state import website_state

_ABSENCE_LABEL = {
    WebsiteStatus.SOCIAL_MEDIA_ONLY: "Tylko media społecznościowe, brak odnalezionej strony",
    WebsiteStatus.DIRECTORY_ONLY: "Tylko wpisy w katalogach, brak odnalezionej strony",
    WebsiteStatus.NO_WEBSITE_DISCOVERED: "Nie odnaleziono oficjalnej strony",
}
OPPORTUNITY_PL = {
    "new_site": "Nowa strona",
    "redesign": "Redesign",
    "insufficient": "Za mało danych",
    "none": "Brak",
}


def _quality_issues(b: Business, cfg: dict) -> list[tuple[int, str]]:
    """Issues seen by OUR fetch of a confirmed site. No evidence → no issue (never guessed)."""
    r = cfg["redesign"]
    q = b.website_quality or {}
    issues: list[tuple[int, str]] = []
    if b.website_free_builder or q.get("free_builder"):
        issues.append((r["free_builder"], "darmowy kreator"))
    if q and not q.get("unreadable"):
        if q.get("https") is False:
            issues.append((r["no_https"], "brak HTTPS"))
        if q.get("viewport") is False:
            issues.append((r["no_mobile_viewport"], "brak wersji mobilnej"))
        year = q.get("copyright_year")
        if year and datetime.now(UTC).year - year >= r["old_copyright_years"]:
            issues.append((r["old_copyright"], f"stopka © {year}"))
    return issues


_INDUSTRY_NOUN = {
    "hospitality": "Firma z branży turystyczno-gastronomicznej",
    "local_services": "Firma usługowa",
}


@dataclass
class ScoreResult:
    score: int
    band: str
    band_label: str
    breakdown: list[dict]
    explanation: str
    opportunity: str = "insufficient"


def _band(score: int, cfg: dict) -> tuple[str, str]:
    for b in cfg["bands"]:
        if score >= b["min"]:
            return b["key"], b["label"]
    last = cfg["bands"][-1]
    return last["key"], last["label"]


@dataclass
class _Scorecard:
    """Points and explanation sentences collected while scoring one business."""

    parts: list[dict] = field(default_factory=list)
    sentences: list[str] = field(default_factory=list)

    def add(self, key: str, points: float, text: str) -> None:
        pts = round(points)
        if pts:
            self.parts.append({"key": key, "points": pts, "text": text})

    def say(self, sentence: str) -> None:
        self.sentences.append(sentence)

    def say_first(self, sentence: str) -> None:
        self.sentences.insert(0, sentence)

    @property
    def total(self) -> int:
        return max(0, min(100, sum(p["points"] for p in self.parts)))


def _absence_status(b: Business, state: str) -> WebsiteStatus:
    if b.website_status in _ABSENCE_LABEL:
        return b.website_status
    if state == "social_only":
        return WebsiteStatus.SOCIAL_MEDIA_ONLY
    return WebsiteStatus.NO_WEBSITE_DISCOVERED


def _score_confirmed_site(b: Business, cfg: dict, card: _Scorecard) -> str:
    issues = _quality_issues(b, cfg)
    if not issues:
        card.say("Firma ma działającą stronę internetową.")
        return "none"
    labels = ", ".join(t for _, t in issues)
    card.add(
        "website",
        min(cfg["redesign"]["cap"], sum(p for p, _ in issues)),
        "Strona do modernizacji: " + labels,
    )
    card.say(f"Firma ma stronę, ale z widocznymi brakami ({labels}).")
    return "redesign"


def _score_missing_site(b: Business, state: str, cfg: dict, card: _Scorecard) -> str:
    factor = cfg["absence_evidence_factor"].get(b.absence_evidence_level or "none", 0.5)
    site_status = _absence_status(b, state)
    card.add(
        "website",
        cfg["website_opportunity"][site_status] * factor,
        f"{_ABSENCE_LABEL[site_status]} (mnożnik pewności {factor:g})",
    )
    card.say("Nie odnaleziono oficjalnej strony internetowej.")
    if site_status == WebsiteStatus.SOCIAL_MEDIA_ONLY:
        card.say("Firma prowadzi profil w mediach społecznościowych.")
    return "new_site"


def _score_website(b: Business, cfg: dict, card: _Scorecard) -> str:
    """Score the website opportunity; returns new_site / redesign / insufficient / none."""
    state = website_state(b)["key"]
    if b.is_chain and state in ("likely", "confirmed", "not_found", "social_only"):
        card.say("Obiekt sieci – strona prowadzona centralnie przez sieć.")
        return "none"
    if state == "confirmed":
        return _score_confirmed_site(b, cfg, card)
    if state in ("social_only", "not_found"):
        return _score_missing_site(b, state, cfg, card)
    if state == "dead":
        card.add(
            "website",
            cfg["website_opportunity"].get(b.website_status, 0),
            "Strona firmy nie działa",
        )
        card.say(
            "Strona firmy nie działa."
            if b.website_reason == "maintenance"
            else "Strona podana w źródłach nie działa."
        )
        return "redesign"
    if state == "likely":
        card.add(
            "website",
            cfg["review_likely_site"],
            "Prawdopodobnie ma stronę – sprawdź przed kontaktem",
        )
        card.say("Znaleziono stronę, która prawdopodobnie należy do firmy – sprawdź ją.")
    elif state == "needs_review":
        reason = review_reason(b.website_status, b.website_evidence, b.website_reason)
        if reason == "unchecked":
            card.add(
                "website", cfg["review_unchecked"], "Strony nie udało się sprawdzić automatycznie"
            )
            card.say("Strona istnieje lub może istnieć – nie udało się jej sprawdzić.")
        elif b.website_reason == "manual_conflict":
            card.say("Decyzja ręczna różni się od automatycznego sprawdzenia – sprawdź.")
    elif state == "not_checked":
        card.say("Strona internetowa nie została jeszcze sprawdzona.")
    return "insufficient"


def _score_market(
    industry: Industry | None, location: Location | None, cfg: dict, card: _Scorecard
) -> None:
    if not industry:
        return
    card.add(
        "industry", cfg["industry_points"] * industry.value_weight, f"Branża: {industry.label_pl}"
    )
    if not location:
        return
    hospitality = industry.group == "hospitality"
    weight = location.tourism_weight if hospitality else location.market_weight
    card.add(
        "market",
        cfg["market_points"] * weight,
        f"Rynek: {location.name} ({'turystyka' if hospitality else 'usługi lokalne'})",
    )
    if hospitality and location.tourism_weight >= 0.8:
        card.say_first(f"Działa w popularnej miejscowości turystycznej ({location.name}).")


def _score_contact_and_activity(b: Business, cfg: dict, card: _Scorecard) -> None:
    if b.phone_e164:
        card.add(
            "contact_phone", cfg["contact"]["valid_phone"], "Poprawny publiczny numer telefonu"
        )
    if b.socials:
        card.add("contact_social", cfg["contact"]["social_profile"], "Profil społecznościowy")
    act = cfg["activity"]
    confidence = b.overture_confidence
    if confidence is not None and confidence >= act["overture_confidence_threshold"]:
        card.add(
            "activity_conf", act["overture_confidence_high"], "Wysoka pewność istnienia w Overture"
        )
    if b.opening_hours:
        card.add("activity_hours", act["opening_hours"], "Podane godziny otwarcia")
    if len(b.providers or []) >= 2:
        card.add(
            "activity_sources", act["multiple_sources"], "Potwierdzona w 2 niezależnych źródłach"
        )


def _score_penalties(b: Business, cfg: dict, card: _Scorecard) -> None:
    pen = cfg["penalties"]
    if not b.phone_e164 and not b.socials and not b.address:
        card.add("penalty_thin", pen["no_contact_no_address"], "Brak telefonu, profilu i adresu")
        card.say("Dostępnych danych jest mało.")
    confidence = b.overture_confidence
    if (
        confidence is not None
        and confidence < pen["low_confidence_threshold"]
        and "osm" not in (b.providers or [])
    ):
        card.add("penalty_conf", pen["low_confidence"], "Niska pewność istnienia firmy")
    if b.is_chain:
        card.add("penalty_chain", pen["chain"], f"Sieć / marka ({b.brand})")
        card.say("To prawdopodobnie sieć lub marka z centralną stroną.")


def _finish_explanation(
    b: Business, industry: Industry | None, band_key: str, opportunity: str, card: _Scorecard
) -> None:
    if industry:
        noun = _INDUSTRY_NOUN.get(industry.group, "Firma")
        card.say_first(f"{noun}: {industry.label_pl.lower()}.")
    channels = [
        x
        for x, ok in (("telefon", bool(b.phone_e164)), ("media społecznościowe", bool(b.socials)))
        if ok
    ]
    if channels:
        card.say("Dostępny kontakt: " + ", ".join(channels) + ".")
    card.say("Brak danych o opiniach w źródłach.")
    if band_key in ("very_high", "high") and opportunity in ("new_site", "redesign"):
        card.say("Warto zweryfikować ręcznie i rozważyć kontakt.")
    card.say_first(f"Szansa: {OPPORTUNITY_PL[opportunity]}.")


def score_business(
    b: Business, industry: Industry | None, location: Location | None, cfg: dict
) -> ScoreResult:
    card = _Scorecard()
    opportunity = _score_website(b, cfg, card)
    _score_market(industry, location, cfg, card)
    _score_contact_and_activity(b, cfg, card)
    _score_penalties(b, cfg, card)
    total = card.total
    band_key, band_label = _band(total, cfg)
    _finish_explanation(b, industry, band_key, opportunity, card)
    return ScoreResult(
        score=int(total),
        band=band_key,
        band_label=band_label,
        breakdown=card.parts,
        explanation=" ".join(card.sentences),
        opportunity=opportunity,
    )
