"""Manual verdicts, data preservation and opportunity scoring (Website Verification 2.0)."""

from sqlalchemy import func, select

from app.models import Business, LeadActivity, LeadStatus, WebsiteStatus
from app.pipeline.runner import apply_manual_verdict, apply_verification, rescore
from app.verification.engine import UrlCheck, VerifyOutput
from app.verification.state import website_state

from .test_ingest_export import _ingest_all


def _out(status, url=None, dead=False, reason=None, quality=None, conf=None):
    return VerifyOutput(
        status=status,
        found_confidence=conf,
        evidence_level="probe",
        website_url=url,
        free_builder=False,
        dead_site=dead,
        checks=[UrlCheck("domain_probe", "https://x.al/", "no_dns")],
        evidence=["auto"],
        reason=reason,
        quality=quality,
    )


def _lead(s, catalog, **kw):
    data = dict(
        name="Marlen Premium Hotel",
        name_normalized="marlen premium hotel",
        country_code="AL",
        city="Sarandë",
        location_key="al-sarande",
        category_key="hotels",
        phone_e164="+355692481691",
        phones=[],
        urls=[],
        socials={"facebook": "https://facebook.com/j"},
        providers=["osm", "overture"],
        website_status=WebsiteStatus.SOCIAL_MEDIA_ONLY,
        absence_evidence_level="probe",
        website_evidence=[],
        lead_status=LeadStatus.WARTO_SKONTAKTOWAC,
        notes="Zadzwonić po 18",
    )
    data.update(kw)
    b = Business(**data)
    s.add(b)
    s.flush()
    rescore(b, catalog)
    return b


def test_manual_site_survives_reverify_and_repeated_discovery(factory, catalog):
    """Regression 10."""
    _ingest_all(factory, catalog)
    with factory() as s:
        b = s.scalars(select(Business).where(Business.phone_e164.is_not(None))).first()
        apply_manual_verdict(
            b,
            "has_site",
            url="https://example-own-site.al/",
            source="website",
            note="Sprawdzone telefonicznie",
        )
        rescore(b, catalog)
        bid = b.id
        s.commit()
    _ingest_all(factory, catalog)  # repeated discovery
    with factory() as s:
        b = s.get(Business, bid)
        # The automated rescan says "social only" – the manual verdict still wins.
        apply_verification(s, b, _out(WebsiteStatus.SOCIAL_MEDIA_ONLY), strict=True)
        rescore(b, catalog)
        s.commit()
        assert b.manual_verdict == "has_site" and b.website_status == WebsiteStatus.WEBSITE_FOUND
        assert b.website_url == "https://example-own-site.al/"
        assert website_state(b)["key"] == "confirmed"
        assert b.manual_note == "Sprawdzone telefonicznie"


def test_contradiction_flags_conflict_instead_of_overwriting(factory, catalog):
    with factory() as s:
        b = _lead(s, catalog)
        apply_manual_verdict(b, "no_site", url=None, source="phone", note=None)
        rescore(b, catalog)
        apply_verification(
            s, b, _out(WebsiteStatus.WEBSITE_FOUND, url="https://marlen.al/", conf=0.9), strict=True
        )
        rescore(b, catalog)
        assert b.manual_verdict == "no_site"
        assert b.website_status != WebsiteStatus.WEBSITE_FOUND and b.website_url is None
        st = website_state(b)
        assert st["key"] == "needs_review" and "ręczna" in st["detail"]
        assert b.opportunity_type == "insufficient"


def test_notes_statuses_and_activities_preserved_through_reverify(factory, catalog):
    """Regression 13."""
    with factory() as s:
        b = _lead(s, catalog)
        s.add(LeadActivity(business_id=b.id, type="note", payload={}))
        s.commit()
        for out in (
            _out(WebsiteStatus.WEBSITE_FOUND, url="https://marlenhotel.com/", conf=0.8),
            _out(WebsiteStatus.WEBSITE_NEEDS_REVIEW, url="https://x.al/", dead=True, reason="dead"),
            _out(WebsiteStatus.SOCIAL_MEDIA_ONLY),
        ):
            apply_verification(s, b, out, strict=True)
            rescore(b, catalog)
        s.commit()
        assert b.lead_status == LeadStatus.WARTO_SKONTAKTOWAC and b.notes == "Zadzwonić po 18"
        n = s.scalar(
            select(func.count()).select_from(LeadActivity).where(LeadActivity.business_id == b.id)
        )
        assert n == 1 + 3  # the note + one status-change activity per change


def test_opportunity_types_and_score_drop_when_site_confirmed(factory, catalog):
    """Regression 16."""
    with factory() as s:
        b = _lead(s, catalog)
        assert b.opportunity_type == "new_site"
        before = b.lead_score
        apply_verification(
            s,
            b,
            _out(
                WebsiteStatus.WEBSITE_FOUND,
                url="https://marlenhotel.com/",
                conf=0.8,
                quality={"https": True, "viewport": True, "copyright_year": 2026},
            ),
            strict=True,
        )
        rescore(b, catalog)
        assert b.opportunity_type == "none" and b.lead_score <= before - 20
        assert "Szansa: Brak" in b.lead_score_explanation
        # The same site without HTTPS and a mobile viewport: a redesign opportunity.
        b.website_quality = {"https": False, "viewport": False, "copyright_year": 2019}
        rescore(b, catalog)
        assert b.opportunity_type == "redesign"
        assert any(p["key"] == "website" and p["points"] == 18 for p in b.lead_score_breakdown)
        # A probable site is "Za mało danych" and never in "Do kontaktu".
        apply_verification(
            s,
            b,
            _out(WebsiteStatus.WEBSITE_NEEDS_REVIEW, url="https://j.al/", reason="likely"),
            strict=True,
        )
        rescore(b, catalog)
        assert b.opportunity_type == "insufficient" and website_state(b)["key"] == "likely"
        apply_verification(
            s,
            b,
            _out(
                WebsiteStatus.WEBSITE_NEEDS_REVIEW,
                url="https://j.al/",
                dead=True,
                reason="maintenance",
            ),
            strict=True,
        )
        rescore(b, catalog)
        assert b.opportunity_type == "redesign" and website_state(b)["key"] == "dead"


def test_chain_hotel_is_not_a_new_website_lead(factory, catalog):
    with factory() as s:
        b = _lead(
            s,
            catalog,
            name="Hotel Saranda Butrinti Affiliated by Meliá",
            website_status=WebsiteStatus.NO_WEBSITE_DISCOVERED,
        )
        assert b.is_chain and b.opportunity_type == "none"
        assert website_state(b)["key"] == "likely"


def test_contact_and_verify_views_match_metrics(factory, catalog):
    from app.leads_query import LeadFilters, build_query
    from app.metrics import is_actionable

    with factory() as s:
        a = _lead(s, catalog, name="Restorant Dzaki", name_normalized="restorant dzaki")
        _lead(
            s,
            catalog,
            name="Frizzantino",
            name_normalized="frizzantino",
            website_status=WebsiteStatus.WEBSITE_NEEDS_REVIEW,
            website_reason="likely",
        )
        s.commit()
        contact = s.scalars(build_query(LeadFilters(view="contact"))).all()
        verify = s.scalars(build_query(LeadFilters(view="verify"))).all()
        assert [b.name for b in verify] == ["Frizzantino"]
        assert all(is_actionable(b) for b in contact)
        assert (a in contact) == is_actionable(a)
