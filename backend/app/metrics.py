"""Actionable-lead metrics. One definition shared by jobs, API, dashboard, CLI and reports."""

from collections import Counter
from collections.abc import Iterable

from app.models import Business, LeadStatus, WebsiteStatus

NO_SITE = {
    WebsiteStatus.NO_WEBSITE_DISCOVERED,
    WebsiteStatus.SOCIAL_MEDIA_ONLY,
    WebsiteStatus.DIRECTORY_ONLY,
}
REVIEW = {WebsiteStatus.WEBSITE_NEEDS_REVIEW, WebsiteStatus.INSUFFICIENT_DATA}


def is_actionable(b: Business, min_score: int = 70) -> bool:
    """Worth contacting now: high score, reachable, and a real website opportunity (no site,
    a dead site, or a confirmed site with visible issues). Probable or unverified sites never
    count – they need a human check first."""
    from app.verification.state import website_state

    state = website_state(b)["key"]
    opportunity = state in ("social_only", "not_found", "dead") or (
        state == "confirmed" and b.opportunity_type == "redesign"
    )
    return (
        (b.lead_score or 0) >= min_score
        and (bool(b.phone_e164) or bool(b.socials))
        and not b.is_chain
        and b.lead_status != LeadStatus.NIE_KONTAKTOWAC
        and opportunity
    )


def compute_metrics(
    businesses: Iterable[Business], min_score: int = 70, open_duplicate_candidates: int = 0
) -> dict:
    items = [b for b in businesses if b.merged_into_id is None]
    status = Counter(b.website_status for b in items)
    evidence = Counter(
        b.absence_evidence_level or "none" for b in items if b.website_status in NO_SITE
    )
    return {
        "discovered": len(items),
        "valid_phone": sum(1 for b in items if b.phone_e164),
        "website_verified": sum(
            1
            for b in items
            if b.website_status == WebsiteStatus.WEBSITE_FOUND
            and (b.website_found_confidence or 0) >= 0.7
        ),
        "no_site_discovered": sum(status[s] for s in NO_SITE),
        "no_site_by_evidence": dict(evidence),
        "social_only": status[WebsiteStatus.SOCIAL_MEDIA_ONLY],
        "needs_review": sum(status[s] for s in REVIEW) + open_duplicate_candidates,
        "actionable_high": sum(1 for b in items if is_actionable(b, min_score)),
        "chains": sum(1 for b in items if b.is_chain),
        "status_breakdown": {str(k): v for k, v in status.items()},
    }
