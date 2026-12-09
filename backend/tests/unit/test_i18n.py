"""English UI language: every text the server produces must come out in English."""

import itertools
import re

import pytest

from app.api.serializers import MANUAL_SOURCE_PL
from app.exports.columns import LEAD_STATUS_PL, WEBSITE_STATUS_PL, all_columns
from app.i18n import localize, pick_lang, tr
from app.models import Business, EvidenceLevel, WebsiteStatus
from app.pipeline.runner import apply_manual_verdict
from app.scoring.engine import OPPORTUNITY_PL, score_business
from app.verification import engine as ve
from app.verification.state import STATES, website_state

# Polish letters or common Polish words left in a translated text mean a missing entry.
POLISH = re.compile(
    r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]|\b(strona|stron[yęa]?|firm[ayę]?|brak|nie|sprawdź|ręcznie|"
    r"potwierdzon[aey]|wynik|źródł\w*|oraz|albo|działa)\b",
    re.I,
)
SAME_IN_BOTH = {"Redesign", "Facebook", "Google Maps", "OpenStreetMap", "Overture Maps"}

INP = ve.VerifyInput(
    name="Bistro Pod Lipami",
    city="Toruń",
    city_aliases=[],
    phones=["+48600100200"],
    urls=[],
    tlds=["pl", "com.pl", "com"],
    has_address=True,
)


def en(text: str) -> str:
    out = tr(text, "en")
    assert not POLISH.search(out), f"untranslated: {text!r} -> {out!r}"
    if text not in SAME_IN_BOTH:
        assert out != text, f"untranslated: {text!r}"
    return out


def test_language_choice():
    assert pick_lang("en", "pl-PL,pl;q=0.9") == "en"  # the user's switch wins
    assert pick_lang(None, "pl-PL,pl;q=0.9") == "pl"
    assert pick_lang(None, "de-DE,en;q=0.8") == "en"
    assert pick_lang("xx", None) == "en"
    assert tr("Nie sprawdzono", "pl") == "Nie sprawdzono"


@pytest.mark.parametrize(
    "labels",
    [
        [label for label, _tone in STATES.values()],
        list(ve._OUTCOME_PL.values()),
        list(ve.EVIDENCE_LABELS.values()),
        list(WEBSITE_STATUS_PL.values()),
        list(LEAD_STATUS_PL.values()),
        list(OPPORTUNITY_PL.values()),
        list(MANUAL_SOURCE_PL.values()),
        [c.header for c in all_columns(extended=True)],
    ],
)
def test_all_labels_have_english(labels):
    for label in labels:
        en(label)


def test_catalog_labels_come_from_yaml(catalog):
    assert tr("Restauracje", "en") == "Restaurants"
    assert tr("Polska", "en") == "Poland"
    for ind in catalog.industries.values():
        assert ind.label_en, ind.key
        assert tr(ind.label_pl, "en") == ind.label_en


def _all_verifications():
    methods = ("source_url", "domain_probe", "duplicate_hint", "brave_search")
    outcomes = list(ve._OUTCOME_PL)
    for method, outcome in itertools.product(methods, outcomes):
        c = ve.UrlCheck(method=method, url="https://bistro.pl/", outcome=outcome)
        c.signals = {"hint": "Bistro Lipa", "known_site": outcome == ve.PARTIAL}
        for social, search in ((False, False), (True, True)):
            yield ve.classify([c], INP, social, not social, True, search)
            dead = ve.UrlCheck(method="source_url", url="http://old.pl/", outcome=ve.DEAD)
            yield ve.classify([dead, c], INP, social, False, True, search)


def test_every_verification_evidence_translates():
    seen = set()
    for out in _all_verifications():
        for line in out.evidence:
            seen.add(line)
            en(line)
        en(
            ve.confidence_label(
                out.status, out.found_confidence, out.evidence_level, out.evidence, out.reason
            )
        )
    assert len(seen) > 15


def _biz(**kw):
    defaults = dict(
        name="Bistro Pod Lipami",
        name_normalized="bistro pod lipami",
        country_code="PL",
        phones=[],
        socials={},
        providers=["osm"],
        urls=[],
        website_evidence=[],
        is_chain=False,
        website_free_builder=False,
    )
    defaults.update(kw)
    return Business(**defaults)


SCENARIOS = [
    dict(
        website_status=WebsiteStatus.NO_WEBSITE_DISCOVERED,
        absence_evidence_level=EvidenceLevel.SEARCH,
    ),
    dict(
        website_status=WebsiteStatus.SOCIAL_MEDIA_ONLY,
        absence_evidence_level=EvidenceLevel.PROBE,
        phone_e164="+48600100200",
        socials={"facebook": "https://facebook.com/1"},
        providers=["osm", "overture"],
        overture_confidence=0.9,
        opening_hours="Mo-Su 10:00-22:00",
    ),
    dict(website_status=WebsiteStatus.INSUFFICIENT_DATA),
    dict(website_status=WebsiteStatus.NOT_CHECKED),
    dict(
        website_status=WebsiteStatus.WEBSITE_FOUND,
        website_found_confidence=0.9,
        website_free_builder=True,
        website_quality={"https": False, "viewport": False, "copyright_year": 2015},
    ),
    dict(website_status=WebsiteStatus.WEBSITE_NEEDS_REVIEW, website_reason="dead"),
    dict(website_status=WebsiteStatus.WEBSITE_NEEDS_REVIEW, website_reason="likely"),
    dict(website_status=WebsiteStatus.WEBSITE_NEEDS_REVIEW, website_reason="unchecked"),
    dict(website_status=WebsiteStatus.WEBSITE_NEEDS_REVIEW, website_reason="manual_conflict"),
    dict(website_status=WebsiteStatus.NO_WEBSITE_DISCOVERED, is_chain=True, brand="Lipa Group"),
]


@pytest.mark.parametrize("fields", SCENARIOS)
def test_scores_and_states_translate(catalog, fields):
    b = _biz(**fields)
    for ind_key, loc_key in (("restaurants", "al-ksamil"), ("plumbing", None)):
        ind = catalog.industry(ind_key)
        loc = catalog.location(loc_key) if loc_key else None
        result = score_business(b, ind, loc, catalog.scoring)
        en(result.explanation)
        for part in result.breakdown:
            en(part["text"])
    state = website_state(b)
    en(state["label"])
    if state["detail"]:
        en(state["detail"])


@pytest.mark.parametrize("verdict", ["has_site", "no_site", "social_only"])
def test_manual_verdict_evidence_translates(verdict):
    b = _biz(website_status=WebsiteStatus.NOT_CHECKED)
    apply_manual_verdict(b, verdict, url=None, source="phone", note=None)
    for line in b.website_evidence:
        en(line)


def test_localize_leaves_business_data_alone():
    data = {"name": "Bistro", "address": "ul. Nie sprawdzono 1", "label": "Nie sprawdzono"}
    assert localize(data, "en") == {
        "name": "Bistro",
        "address": "ul. Nie sprawdzono 1",
        "label": "Not checked",
    }
    assert tr("bistro-pod-lipami.pl (nie działa)", "en") == "bistro-pod-lipami.pl (does not work)"


def test_domain_lists_with_commas_inside_outcomes():
    text = (
        "Sprawdzono 3 prawdopodobnych domen: a.pl (inna firma lub brak dopasowania), "
        "a.com (strona parkingowa, wygasła lub w budowie), a.com.pl (nie działa)"
    )
    assert en(text) == (
        "Checked 3 likely domains: a.pl (another business or no match), "
        "a.com (parked, expired or under construction), a.com.pl (does not work)"
    )
