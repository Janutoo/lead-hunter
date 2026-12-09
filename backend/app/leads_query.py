"""Shared lead filtering used by the API table, exports and the CLI."""

from pydantic import BaseModel, Field
from sqlalchemy import Select, and_, asc, desc, func, or_, select

from app.metrics import NO_SITE
from app.models import Business, JobBusiness, LeadStatus, WebsiteStatus

SORTABLE = {
    "score": Business.lead_score,
    "name": Business.name,
    "city": Business.city,
    "first_seen": Business.first_seen_at,
    "updated": Business.updated_at,
    "status": Business.lead_status,
}


class LeadFilters(BaseModel):
    q: str | None = Field(default=None, max_length=200)
    country: str | None = None
    cities: list[str] = Field(default_factory=list)  # location keys
    industries: list[str] = Field(default_factory=list)
    website_statuses: list[str] = Field(default_factory=list)
    website_states: list[str] = Field(default_factory=list)  # display states
    opportunities: list[str] = Field(default_factory=list)
    manual_checked: bool | None = None
    google_checked: bool | None = None
    lead_statuses: list[str] = Field(default_factory=list)
    min_score: int | None = None
    has_phone: bool | None = None
    include_chains: bool = False
    view: str = "best"  # best | all | contact | verify | contacted | blocked
    job_id: str | None = None
    ids: list[str] = Field(default_factory=list, max_length=20_000)


OPEN_STATUSES = [
    LeadStatus.NOWY,
    LeadStatus.DO_SPRAWDZENIA,
    LeadStatus.WARTO_SKONTAKTOWAC,
    LeadStatus.WIADOMOSC_PRZYGOTOWANA,
]
CONTACTED_STATUSES = [
    LeadStatus.SKONTAKTOWANO,
    LeadStatus.ODPOWIEDZIAL,
    LeadStatus.ZAINTERESOWANY,
    LeadStatus.NIEZAINTERESOWANY,
    LeadStatus.KLIENT,
]


def contact_condition(min_score: int = 70):
    """SQL twin of metrics.is_actionable (+ not contacted yet): the "Do kontaktu" queue."""
    return and_(
        Business.lead_score >= min_score,
        or_(
            Business.phone_e164.is_not(None),
            func.coalesce(func.json(Business.socials), "{}") != "{}",
        ),
        Business.is_chain.is_(False),
        or_(
            Business.website_state.in_(["social_only", "not_found", "dead"]),
            and_(Business.website_state == "confirmed", Business.opportunity_type == "redesign"),
        ),
        Business.lead_status.in_(OPEN_STATUSES),
    )


def verify_condition():
    """The "Do weryfikacji strony" queue: a human must look at the website first."""
    return and_(
        Business.website_state.in_(["likely", "needs_review"]),
        Business.lead_status != LeadStatus.NIE_KONTAKTOWAC,
    )


def best_condition():
    """The default "best leads" view: no working website found, decent score, not a chain."""
    return and_(
        Business.lead_score >= 40,
        or_(
            Business.website_state.in_(["social_only", "not_found", "dead"]),
            and_(
                Business.website_state.is_(None),
                Business.website_status.in_([*NO_SITE, WebsiteStatus.WEBSITE_NEEDS_REVIEW]),
            ),
        ),
        Business.is_chain.is_(False),
        Business.lead_status != LeadStatus.NIE_KONTAKTOWAC,
    )


VIEW_CONDITIONS = {
    "best": best_condition,
    "contact": contact_condition,
    "verify": verify_condition,
    "contacted": lambda: Business.lead_status.in_(CONTACTED_STATUSES),
    "blocked": lambda: Business.lead_status == LeadStatus.NIE_KONTAKTOWAC,
}


def _is_set(column, wanted: bool | None):
    """`column IS NOT NULL` when wanted is True, `IS NULL` when False, no filter when None."""
    if wanted is None:
        return None
    return column.is_not(None) if wanted else column.is_(None)


def _search_condition(q: str):
    like = f"%{q.strip()}%"
    return or_(
        Business.name.ilike(like),
        Business.name_normalized.ilike(like),
        Business.address.ilike(like),
        Business.phone_e164.ilike(like),
    )


def _filter_conditions(f: LeadFilters) -> list:
    """Every WHERE clause the filters ask for (empty lists and None mean "no filter")."""
    conditions = [Business.merged_into_id.is_(None)]
    if f.ids:
        conditions.append(Business.id.in_(f.ids))
    if f.job_id:
        job_leads = select(JobBusiness.business_id).where(JobBusiness.job_id == f.job_id)
        conditions.append(Business.id.in_(job_leads))
    if f.view in VIEW_CONDITIONS:
        conditions.append(VIEW_CONDITIONS[f.view]())
    if f.view not in ("best", "contact") and not f.include_chains:
        conditions.append(Business.is_chain.is_(False))
    if f.q:
        conditions.append(_search_condition(f.q))
    if f.country:
        conditions.append(Business.country_code == f.country.upper())
    if f.min_score is not None:
        conditions.append(Business.lead_score >= f.min_score)
    in_lists = [
        (Business.location_key, f.cities),
        (Business.category_key, f.industries),
        (Business.website_status, f.website_statuses),
        (Business.website_state, f.website_states),
        (Business.opportunity_type, f.opportunities),
        (Business.lead_status, f.lead_statuses),
    ]
    conditions += [column.in_(values) for column, values in in_lists if values]
    presence = [
        _is_set(Business.manual_verdict, f.manual_checked),
        _is_set(Business.google_checked_at, f.google_checked),
        _is_set(Business.phone_e164, f.has_phone),
    ]
    conditions += [c for c in presence if c is not None]
    return conditions


def build_query(f: LeadFilters, sort: str = "score", direction: str = "desc") -> Select:
    stmt = select(Business).where(*_filter_conditions(f))
    col = SORTABLE.get(sort, Business.lead_score)
    order = desc(col) if direction == "desc" else asc(col)
    return stmt.order_by(order.nulls_last(), Business.name)
