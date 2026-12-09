"""Single source of truth for export columns. Unknown values are 'Brak danych', never 0.

Headers and labels are written in the request's language (see app.i18n); business data
(names, addresses, phones, URLs, notes) is exported as it is.

Only storable data is exported (OSM, Overture, our own verification, user fields).
Google/Brave API content is never exported.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.catalog.loader import Catalog
from app.i18n import tr
from app.models import Business
from app.scoring.engine import OPPORTUNITY_PL
from app.verification.engine import confidence_label, review_reason
from app.verification.state import website_state

NO_DATA = "Brak danych"

WEBSITE_STATUS_PL = {
    "WEBSITE_FOUND": "Strona znaleziona",
    "NO_WEBSITE_DISCOVERED": "Nie odnaleziono strony",
    "SOCIAL_MEDIA_ONLY": "Tylko media społecznościowe",
    "DIRECTORY_ONLY": "Tylko katalogi/portale",
    "WEBSITE_NEEDS_REVIEW": "Do ręcznej weryfikacji",
    "INSUFFICIENT_DATA": "Za mało danych",
    "NOT_CHECKED": "Nie sprawdzono",
}

LEAD_STATUS_PL = {
    "NOWY": "Nowy",
    "DO_SPRAWDZENIA": "Do sprawdzenia",
    "WARTO_SKONTAKTOWAC": "Warto skontaktować",
    "WIADOMOSC_PRZYGOTOWANA": "Wiadomość przygotowana",
    "SKONTAKTOWANO": "Skontaktowano",
    "ODPOWIEDZIAL": "Odpowiedział",
    "ZAINTERESOWANY": "Zainteresowany",
    "NIEZAINTERESOWANY": "Niezainteresowany",
    "KLIENT": "Klient",
    "NIE_KONTAKTOWAC": "Nie kontaktować",
}

PROVIDER_PL = {"osm": "OpenStreetMap", "overture": "Overture Maps"}


@dataclass(frozen=True)
class Column:
    header: str
    width: int
    get: Callable[[Business, Catalog], object]
    link: bool = False
    data: bool = False  # business data: never translated


def _or_no_data(v):
    return v if v not in (None, "", []) else NO_DATA


def _industry(b: Business, c: Catalog) -> str:
    ind = c.industries.get(b.category_key or "")
    return ind.label_pl if ind else _or_no_data(b.category_key)


def _country(b: Business, c: Catalog) -> str:
    co = c.countries.get(b.country_code)
    return co.name_pl if co else b.country_code


def _phone(b: Business, _c: Catalog) -> str:
    if not b.phones:
        return NO_DATA
    return ", ".join(p["national"] for p in b.phones)


def _website(b: Business, _c: Catalog) -> str:
    reason = review_reason(b.website_status, b.website_evidence, b.website_reason)
    if b.website_url and reason:
        note = {
            "likely": "prawdopodobna strona – sprawdź",
            "dead": "nie działa",
            "unchecked": "nie odpowiada – sprawdź",
        }[reason]
        return f"{b.website_url} ({note})"
    if b.website_url:
        return b.website_url
    social = next(iter((b.socials or {}).values()), None)
    return f"(brak strony) {social}" if social else NO_DATA


def _manual(b: Business) -> str:
    if not b.manual_verdict:
        return ""
    label = {
        "has_site": "ma stronę",
        "no_site": "brak strony",
        "social_only": "tylko social media",
    }.get(b.manual_verdict, b.manual_verdict)
    when = b.manual_at.strftime("%Y-%m-%d") if b.manual_at else ""
    return f"{label} ({b.manual_source or 'inne'}, {when})"


def _source(b: Business, _c: Catalog) -> str:
    names = [PROVIDER_PL.get(p, p) for p in b.providers or []]
    return ", ".join(names) if names else NO_DATA


def _date(b: Business, _c: Catalog) -> str:
    return b.first_seen_at.strftime("%Y-%m-%d") if b.first_seen_at else NO_DATA


def _score(b: Business, _c: Catalog):
    return b.lead_score if b.lead_score is not None else NO_DATA


COLUMNS: list[Column] = [
    Column("Nazwa firmy", 34, lambda b, c: b.name, data=True),
    Column("Kraj", 10, _country),
    Column("Miasto", 14, lambda b, c: b.city or tr(NO_DATA), data=True),
    Column("Branża", 22, _industry),
    Column("Adres", 30, lambda b, c: b.address or tr(NO_DATA), data=True),
    Column("Telefon", 22, _phone),
    Column("Strona WWW", 34, _website, link=True),
    Column("Status strony", 24, lambda b, c: website_state(b)["label"]),
    Column(
        "Pewność weryfikacji",
        30,
        lambda b, c: confidence_label(
            b.website_status,
            b.website_found_confidence,
            b.absence_evidence_level,
            b.website_evidence,
            b.website_reason,
        ),
    ),
    Column("Liczba opinii", 12, lambda b, c: NO_DATA),
    Column("Ocena", 10, lambda b, c: NO_DATA),
    Column("Potencjał", 10, _score),
    Column("Szansa", 16, lambda b, c: OPPORTUNITY_PL.get(b.opportunity_type or "", NO_DATA)),
    Column(
        "Link do wizytówki", 34, lambda b, c: _or_no_data(b.source_url or b.maps_url), link=True
    ),
    Column("Źródło", 24, _source),
    Column("Data znalezienia", 14, _date),
    Column("Status leada", 18, lambda b, c: LEAD_STATUS_PL.get(b.lead_status, b.lead_status)),
    Column("Notatki", 30, lambda b, c: b.notes or "", data=True),
]

EXTRA_COLUMNS: list[Column] = [
    Column("Uzasadnienie potencjału", 60, lambda b, c: b.lead_score_explanation or ""),
    Column(
        "Dowody weryfikacji strony",
        60,
        lambda b, c: " | ".join(tr(e) for e in b.website_evidence or []),
        data=True,
    ),
    Column("Weryfikacja ręczna", 24, lambda b, c: _manual(b)),
    Column("Google Maps (wyszukiwanie)", 34, lambda b, c: b.maps_url or "", link=True),
    Column("ID leada", 38, lambda b, c: b.id, data=True),
]


def _out(col: Column, value: object) -> object:
    return tr(value) if isinstance(value, str) and not col.data else value


def row_values(b: Business, catalog: Catalog, extended: bool = True) -> list:
    return [_out(col, col.get(b, catalog)) for col in all_columns(extended)]


def headers(extended: bool = True) -> list[str]:
    return [tr(col.header) for col in all_columns(extended)]


def all_columns(extended: bool = True) -> list[Column]:
    return COLUMNS + (EXTRA_COLUMNS if extended else [])
