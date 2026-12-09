from app.models import Business, EvidenceLevel, WebsiteStatus
from app.scoring.engine import score_business
from app.verification.engine import (
    DEAD,
    NO_DNS,
    NO_MATCH,
    PARTIAL,
    REACHABLE,
    VERIFIED,
    UrlCheck,
    VerifyInput,
    classify,
)
from app.verification.page import analyze_page, name_in_domain
from app.verification.probe import candidate_domains

INP = VerifyInput(
    name="Piceri Brisol",
    city="Ksamil",
    city_aliases=[],
    phones=["+355692326766"],
    urls=[],
    tlds=["al", "com.al", "com"],
    has_address=True,
)


def chk(method, outcome, url="https://x.al/"):
    return UrlCheck(method=method, url=url, outcome=outcome)


def test_verified_source_is_found_high():
    out = classify([chk("source_url", VERIFIED)], INP, False, False, True)
    assert out.status == WebsiteStatus.WEBSITE_FOUND and out.found_confidence == 0.9
    assert out.evidence_level is None


def test_reachable_source_is_found_medium():
    out = classify([chk("source_url", REACHABLE)], INP, True, False, False)
    assert out.status == WebsiteStatus.WEBSITE_FOUND and out.found_confidence == 0.7


def test_dead_source_needs_review_and_flags_dead():
    out = classify([chk("source_url", DEAD), chk("domain_probe", NO_DNS)], INP, True, False, True)
    assert out.status == WebsiteStatus.WEBSITE_NEEDS_REVIEW and out.dead_site


def test_social_only_with_probe_level():
    out = classify([chk("domain_probe", NO_DNS)], INP, True, False, True)
    assert out.status == WebsiteStatus.SOCIAL_MEDIA_ONLY
    assert out.evidence_level == EvidenceLevel.PROBE
    assert out.found_confidence is None


def test_partial_probe_hits_never_change_status():
    # sunset.com titled "Sunset" is not evidence about "Sunset" in Ksamil.
    checks = [chk("domain_probe", PARTIAL), chk("domain_probe", NO_MATCH)]
    out = classify(checks, INP, False, False, True)
    assert out.status == WebsiteStatus.NO_WEBSITE_DISCOVERED


def test_probe_verified_found():
    out = classify([chk("domain_probe", VERIFIED, "https://brisol.al/")], INP, False, False, True)
    assert out.status == WebsiteStatus.WEBSITE_FOUND and out.found_confidence == 0.8


def test_free_checks_never_exceed_probe_level():
    out = classify([], INP, False, False, probe_ran=False)
    assert out.evidence_level == EvidenceLevel.SOURCES
    out = classify([chk("domain_probe", NO_DNS)], INP, False, False, probe_ran=True)
    assert out.evidence_level == EvidenceLevel.PROBE


def test_insufficient_data():
    bare = VerifyInput(name="X", city="Ksamil", city_aliases=[], phones=[], urls=[], tlds=["al"])
    out = classify([], bare, False, False, False)
    assert out.status == WebsiteStatus.INSUFFICIENT_DATA


def test_page_signals_name_phone_city():
    html = """<html><head><title>Piceri Brisol – Ksamil</title></head>
    <body><h1>Brisol</h1><p>Rezervime: +355 69 232 6766</p><p>Ksamil, Sarandë</p></body></html>"""
    sig = analyze_page(html, "Piceri Brisol", ["Ksamil"], ["692326766"], [])
    assert sig.name_in_head and sig.phone_match and sig.city_match and not sig.placeholder


def test_page_parked_detection():
    html = "<html><title>brisol.com is for sale | HugeDomains</title><body>Buy this domain</body>"
    sig = analyze_page(html, "Brisol", [], [], ["coming soon"])
    assert sig.parked and sig.placeholder


def test_name_in_domain():
    assert name_in_domain("Bar Restaurant Solanda", "restorantsolanda.com")
    assert name_in_domain("GREG Restaurant", "gregrestaurant.al")
    assert not name_in_domain("Sunset", "sunrise.al")


def test_candidate_domains_prefers_country_tlds():
    d = candidate_domains("Piceri Brisol", "Ksamil", ["al", "com.al", "com"])
    assert d[0] == "brisol.al"
    assert "brisol.com" in d and len(d) <= 12
    # Too-short generic cores are not probed on .com
    assert "luna.com" not in candidate_domains("Luna", "Ksamil", ["al", "com"])


def _biz(**kw):
    defaults = dict(
        name="Test",
        name_normalized="test",
        country_code="AL",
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


def test_scoring_prefers_social_only_with_contact(catalog):
    ind = catalog.industry("restaurants")
    loc = catalog.location("al-ksamil")
    strong = _biz(
        website_status=WebsiteStatus.SOCIAL_MEDIA_ONLY,
        absence_evidence_level=EvidenceLevel.PROBE,
        phone_e164="+355692326766",
        socials={"facebook": "https://facebook.com/1"},
        providers=["osm", "overture"],
        overture_confidence=0.9,
        address="Rruga 1",
    )
    weak = _biz(website_status=WebsiteStatus.INSUFFICIENT_DATA)
    found = _biz(
        website_status=WebsiteStatus.WEBSITE_FOUND,
        website_found_confidence=0.9,
        phone_e164="+355692326766",
    )
    s1, s2, s3 = (score_business(b, ind, loc, catalog.scoring) for b in (strong, weak, found))
    assert s1.score >= 70 > s3.score
    assert s2.score < 40
    assert "Nie odnaleziono oficjalnej strony" in s1.explanation
    assert "Brak danych o opiniach" in s1.explanation
    assert all(p["text"] for p in s1.breakdown)


def test_chain_penalty(catalog):
    ind = catalog.industry("restaurants")
    b = _biz(
        website_status=WebsiteStatus.NO_WEBSITE_DISCOVERED,
        absence_evidence_level=EvidenceLevel.PROBE,
        is_chain=True,
        brand="McDonald's",
        phone_e164="+355692326766",
    )
    assert score_business(b, ind, None, catalog.scoring).score < 40


def test_absence_confidence_scales_score(catalog):
    ind = catalog.industry("restaurants")
    s = {
        lvl: score_business(
            _biz(website_status=WebsiteStatus.NO_WEBSITE_DISCOVERED, absence_evidence_level=lvl),
            ind,
            None,
            catalog.scoring,
        ).score
        for lvl in ("sources", "probe", "search", "manual")
    }
    assert s["sources"] < s["probe"] < s["search"] < s["manual"]


def test_timeout_is_not_dead():
    from app.verification.engine import TIMEOUT

    out = classify([chk("source_url", TIMEOUT)], INP, True, False, True)
    assert out.status == WebsiteStatus.WEBSITE_NEEDS_REVIEW and not out.dead_site


def test_charset_parsing_is_robust():
    from app.verification.safe_fetch import _charset

    assert _charset("text/html; charset=utf-8><meta", b"") == "utf-8"
    assert _charset(None, b'<meta charset="windows-1250">') == "windows-1250"
    assert _charset("text/html; charset=bogus-xyz", b"") == "utf-8"


async def test_probe_rejects_generic_name_without_phone(catalog):
    """Regression: 'Luna' restaurant matched luna.com.al (an AI assistant mentioning Ksamil)."""
    from app.verification.engine import Verifier
    from app.verification.safe_fetch import FetchResult

    class FakeFetcher:
        async def fetch(self, url, max_redirects=5, timeout_s=None, **kw):
            html = (
                "<html><head><title>Luna — asistentja jote shqip</title></head><body>"
                "Pyet Lunën për Ksamil, Sarandë dhe më shumë.</body></html>"
            )
            return FetchResult(
                url=url, final_url=url, status=200, content_type="text/html", text=html
            )

    v = Verifier(FakeFetcher(), catalog.domains)
    inp = VerifyInput(
        name="Luna",
        city="Ksamil",
        city_aliases=[],
        phones=["+355693999639"],
        urls=[],
        tlds=["al"],
        has_address=True,
        group="hospitality",
    )
    c = await v.check_url("https://luna.com.al/", inp, "domain_probe")
    assert c.outcome != VERIFIED

    # The same page WITH the phone number is a confirmation.
    class PhoneFetcher(FakeFetcher):
        async def fetch(self, url, max_redirects=5, timeout_s=None, **kw):
            r = await super().fetch(url)
            r.text += "<p>Tel: +355 69 399 9639</p>"
            return r

    v2 = Verifier(PhoneFetcher(), catalog.domains)
    assert (await v2.check_url("https://luna.com.al/", inp, "domain_probe")).outcome == VERIFIED


class _Page:
    def __init__(self, html):
        self.html = html

    async def fetch(self, url, max_redirects=5, timeout_s=None, **kw):
        from app.verification.safe_fetch import FetchResult

        return FetchResult(
            url=url, final_url=url, status=200, content_type="text/html", text=self.html
        )


def _inp(name, city, group="hospitality", aliases=()):
    return VerifyInput(
        name=name,
        city=city,
        city_aliases=list(aliases),
        phones=["+355691111111"],
        urls=[],
        tlds=["al", "com.al", "com"],
        has_address=True,
        group=group,
    )


async def test_js_app_shell_with_exact_title_is_likely_site(catalog):
    """Regression: vora-park.al is a React shell titled 'Vora Park Resort' (real site)."""
    from app.verification.engine import LIKELY, Verifier

    shell = (
        '<html><head><title>Vora Park Resort</title><script src="/a.js"></script></head>'
        '<body><div id="root"></div></body></html>'
    )
    v = Verifier(_Page(shell), catalog.domains)
    c = await v.check_url(
        "https://vora-park.al/", _inp("Vora Park Resort", "Shkodër"), "domain_probe"
    )
    assert c.outcome == LIKELY
    dead_source = chk("source_url", DEAD, "http://vorapark.com/")
    out = classify([dead_source, c], _inp("Vora Park Resort", "Shkodër"), True, False, True)
    # A probable live site outranks the dead old domain: not a top "dead website" lead.
    assert out.status == WebsiteStatus.WEBSITE_NEEDS_REVIEW and not out.dead_site
    assert "Prawdopodobna strona" in " ".join(out.evidence)


async def test_generic_short_names_never_become_likely(catalog):
    from app.verification.engine import LIKELY, Verifier

    shell = "<html><head><title>Luna</title></head><body><div id='root'></div></body></html>"
    v = Verifier(_Page(shell), catalog.domains)
    c = await v.check_url("https://luna.al/", _inp("Luna", "Ksamil"), "domain_probe")
    assert c.outcome != LIKELY


async def test_page_about_another_town_stays_partial(catalog):
    from app.verification.engine import PARTIAL, Verifier

    html = (
        "<html><head><title>Hotel Bella Vista</title></head><body>" + "Hotel in Durrës by the "
        "sea, rooms and restaurant. " * 20 + "</body></html>"
    )
    v = Verifier(_Page(html), catalog.domains)
    inp = _inp("Bella Vista", "Ksamil")
    inp.other_places = ["Durrës", "Sarandë"]  # the pipeline passes the country's other towns
    c = await v.check_url("https://bellavista.al/", inp, "domain_probe")
    assert c.outcome == PARTIAL


async def test_city_name_forms_and_five_letter_names_on_country_tld(catalog):
    """Regression: varen.al ('Varen', Himara) – definite city form + distinctive on .al."""
    from app.verification.engine import Verifier

    html = (
        "<html><head><title>Varen</title></head><body>" + "Restaurant Varen in Himara, "
        "fresh fish and menu. " * 15 + "</body></html>"
    )
    v = Verifier(_Page(html), catalog.domains)
    loc = catalog.location("al-himare")
    c = await v.check_url(
        "https://varen.al/", _inp("Varen", "Himarë", aliases=loc.aliases), "domain_probe"
    )
    assert c.outcome == VERIFIED


def test_review_reasons_score_differently(catalog):
    ind = catalog.industry("restaurants")
    loc = catalog.location("al-ksamil")
    base = dict(
        website_status=WebsiteStatus.WEBSITE_NEEDS_REVIEW,
        phone_e164="+355691111111",
        socials={"facebook": "x"},
    )
    dead = score_business(
        _biz(**base, website_evidence=["Podana strona nie działa"]), ind, loc, catalog.scoring
    )
    likely = score_business(
        _biz(
            **base,
            website_evidence=["Strona ze źródła x: nie działa", "Prawdopodobna strona firmy: y.al"],
        ),
        ind,
        loc,
        catalog.scoring,
    )
    assert dead.score >= 70 > likely.score


async def test_parked_and_unrelated_brand_pages_are_not_likely(catalog):
    """Regressions from real data: verona.com, peshku.com, Disney, Liman in another town."""
    from app.verification.engine import LIKELY, Verifier

    cases = [
        ("Verona", "https://verona.com/", "<html><title>Verona.com</title><body></body></html>"),
        ("Restorant Peshku", "http://peshku.com/", "<html><title>peshku.com</title></html>"),
        (
            "Bar Restorant Alpinella",
            "https://alpinella.com/",
            "<html><title>alpinella.com - alpinella Zasoby i informacje.</title></html>",
        ),
        (
            "Disney Club",
            "https://disneyclub.com/",
            "<html><title>Disney Online - The Official Home Page</title><body><div id=root></div>",
        ),
    ]
    for name, url, html in cases:
        c = await Verifier(_Page(html), catalog.domains).check_url(
            url, _inp(name, "Durrës"), "domain_probe"
        )
        assert c.outcome != LIKELY, (name, c.outcome)
    liman = "<html><title>Liman Premium Restaurant - Berat Castle</title><body></body></html>"
    inp = _inp("Liman", "Gjirokastër")
    inp.other_places = ["Berat", "Vlorë"]
    c = await Verifier(_Page(liman), catalog.domains).check_url(
        "https://liman.al/", inp, "domain_probe"
    )
    assert c.outcome != LIKELY


async def test_type_word_in_title_on_com_is_likely(catalog):
    from app.verification.engine import LIKELY, Verifier

    html = "<html><title>Corvetta Hotel</title><body><div id='root'></div></body></html>"
    c = await Verifier(_Page(html), catalog.domains).check_url(
        "https://hotelcorvetta.com/", _inp("Hotel Corvetta", "Sarandë"), "domain_probe"
    )
    assert c.outcome == LIKELY


async def test_readable_namesake_abroad_is_not_likely(catalog):
    """Regression: anchorseafoodrestaurant.com is a restaurant in Vermont, not in Ksamil."""
    from app.verification.engine import LIKELY, Verifier

    html = (
        "<html><title>Anchor Seafood, Wilmington, VT 05363</title><body>"
        + "Seafood restaurant menu, reservations, Wilmington Vermont. " * 20
        + "</body></html>"
    )
    c = await Verifier(_Page(html), catalog.domains).check_url(
        "http://anchorseafoodrestaurant.com/",
        _inp("Anchor Seafood Restaurant", "Ksamil"),
        "domain_probe",
    )
    assert c.outcome != LIKELY


async def test_brand_title_equal_to_domain_label_is_not_parked(catalog):
    from app.verification.engine import LIKELY, Verifier

    html = "<html><title>Frizzantino</title><body><div id='root'></div></body></html>"
    c = await Verifier(_Page(html), catalog.domains).check_url(
        "https://frizzantino.al/", _inp("Frizzantino", "Durrës"), "domain_probe"
    )
    assert c.outcome == LIKELY


async def test_short_type_words_match_whole_words_only(catalog):
    from app.verification.engine import LIKELY, Verifier

    html = "<html><title>Viña Carmen – La primera viña de Chile</title><body></body></html>"
    c = await Verifier(_Page(html), catalog.domains).check_url(
        "https://carmen.com/", _inp("Hotel Carmen", "Shkodër"), "domain_probe"
    )
    assert c.outcome != LIKELY


async def test_exact_full_name_title_on_js_site_is_likely(catalog):
    """Regression: pastatetavor.com (real, JS-rendered) – listed URL 'pasta.tetavor' is a typo."""
    from app.verification.engine import LIKELY, Verifier

    html = "<html><title>Pasta te Tavor</title><body><div id='root'></div></body></html>"
    c = await Verifier(_Page(html), catalog.domains).check_url(
        "https://pastatetavor.com/", _inp("Pasta te Tavor", "Shkodër"), "domain_probe"
    )
    assert c.outcome == LIKELY
