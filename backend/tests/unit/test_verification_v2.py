"""Website Verification 2.0 regressions, all from real leads found in the 2026-10-17 audit."""

from app.models import WebsiteStatus
from app.verification.engine import (
    BLOCKED,
    HIJACKED,
    LIKELY,
    MAINTENANCE,
    NO_DNS,
    PLACEHOLDER,
    VERIFIED,
    UrlCheck,
    Verifier,
    VerifyInput,
    classify,
    review_reason,
)
from app.verification.probe import candidate_domains
from app.verification.safe_fetch import FetchResult


def _inp(
    name,
    city,
    phones=("+355691111111",),
    urls=(),
    tlds=("al", "com.al", "com"),
    aliases=(),
    hints=(),
    rejected=(),
):
    return VerifyInput(
        name=name,
        city=city,
        city_aliases=list(aliases),
        phones=list(phones),
        urls=list(urls),
        tlds=list(tlds),
        has_address=True,
        group="hospitality",
        hints=list(hints),
        rejected_domains=list(rejected),
    )


class Sites:
    """Fake fetcher: url prefix -> (status, html). Unknown hosts do not resolve."""

    def __init__(self, pages, blocked_until_retry=()):
        self.pages = pages
        self.blocked_until_retry = set(blocked_until_retry)
        self.calls = []

    async def fetch(self, url, max_redirects=5, timeout_s=None, user_agent=None):
        self.calls.append((url, user_agent))
        for prefix, (status, html) in self.pages.items():
            if url.startswith(prefix):
                if prefix in self.blocked_until_retry and not user_agent:
                    return FetchResult(url=url, final_url=url, status=429, text="")
                return FetchResult(
                    url=url, final_url=url, status=status, content_type="text/html", text=html
                )
        return FetchResult(url=url, error="dns_error")


def test_core_plus_type_word_domains_are_probed():
    """marlenhotel.com (Marlen Premium Hotel, Sarandë) was never tried."""
    d = candidate_domains("Marlen Premium Hotel", "Sarandë", ["al", "com.al", "com"])
    assert "marlenhotel.com" in d and len(d) <= 12
    assert "hotelvento.al" in candidate_domains("Hotel Vento", "Berat", ["al", "com.al", "com"])
    assert "vilamucho.al" in candidate_domains("Villa Mucho", "Sarandë", ["al", "com"])


async def test_rate_limited_site_is_retried_with_crawler_agent(catalog):
    """wildwest.al answered 403/429 during the burst, 200 on a later request."""
    html = (
        "<html><title>Wild West Restaurant BBQ Beer Bar Durres Albania</title><body>"
        + "Restaurant BBQ, menu, Durrës. " * 30
        + "</body></html>"
    )
    f = Sites({"https://wildwest.al/": (200, html)}, blocked_until_retry={"https://wildwest.al/"})
    c = await Verifier(f, catalog.domains).check_url(
        "https://wildwest.al/", _inp("Wild West", "Durrës", aliases=["Durres"]), "domain_probe"
    )
    assert c.outcome == VERIFIED
    assert any(ua and "LeadHunter" in ua for _, ua in f.calls)


async def test_blocked_domain_with_full_name_needs_review_not_social(catalog):
    challenge = "<html><title>Just a moment...</title><body>cf-chl</body></html>"
    v = Verifier(Sites({"https://bellasicily.al/": (403, challenge)}), catalog.domains)
    inp = _inp("La Bella Sicily", "Tiranë")
    c = await v.check_url("https://bellasicily.al/", inp, "domain_probe")
    assert c.outcome == BLOCKED and c.signals["strong_domain"] and c.signals["challenge"]
    out = classify([c], inp, True, False, True)
    assert out.status == WebsiteStatus.WEBSITE_NEEDS_REVIEW and out.reason == "blocked_domain"
    assert review_reason(out.status, out.evidence, out.reason) == "unchecked"


async def test_blocked_generic_domain_is_not_evidence(catalog):
    challenge = "<html><title>Just a moment...</title></html>"
    v = Verifier(Sites({"https://panorama.al/": (403, challenge)}), catalog.domains)
    inp = _inp("Hotel- Taverna Panorama", "Berat")
    c = await v.check_url("https://panorama.al/", inp, "domain_probe")
    assert not c.signals["strong_domain"]
    assert classify([c], inp, True, False, True).status == WebsiteStatus.SOCIAL_MEDIA_ONLY


async def test_listed_site_behind_bot_wall_is_likely(catalog):
    """petithotelnorva.com (Norva, Shkodër): Cloudflare challenge, name in domain."""
    challenge = "<html><title>Just a moment...</title></html>"
    url = "https://petithotelnorva.com/restaurant-norva"
    v = Verifier(Sites({url: (403, challenge)}), catalog.domains)
    src = [{"kind": "official", "url": url, "host": "petithotelnorva.com"}]
    out = await v.verify(_inp("Norva", "Shkodër", urls=src))
    # "norva" alone is 5 letters: strong only with a longer core – stays unchecked, never dead.
    assert out.status == WebsiteStatus.WEBSITE_NEEDS_REVIEW and not out.dead_site
    assert out.reason in ("likely_blocked", "unchecked")


async def test_hijacked_gambling_site_is_not_a_website(catalog):
    """rosegardenhotel.al now serves Indonesian slot spam."""
    spam = (
        "<html><title>PATENJITU - Markas Besar Slot Gacor Terbaru</title><body>"
        + "situs slot gacor maxwin " * 50
        + "</body></html>"
    )
    url = "http://rosegardenhotel.al/"
    v = Verifier(Sites({url: (200, spam)}), catalog.domains)
    src = [{"kind": "official", "url": url, "host": "rosegardenhotel.al"}]
    out = await v.verify(_inp("Rose Garden Hotel", "Shkodër", urls=src))
    assert out.checks[0].outcome == HIJACKED
    assert out.status == WebsiteStatus.WEBSITE_NEEDS_REVIEW and out.dead_site


async def test_domain_for_sale_and_js_lander_are_parked(catalog):
    sale = "<html><title>Kaisushi.com for sale</title><body></body></html>"
    lander = (
        '<html><head><script>window.onload=function(){window.location.href="/lander"}'
        "</script></head></html>"
    )
    for url, html in (("https://kaisushi.com/", sale), ("https://amosushi.com/", lander)):
        v = Verifier(Sites({url: (200, html)}), catalog.domains)
        src = [{"kind": "official", "url": url, "host": url.split("/")[2]}]
        out = await v.verify(_inp("Kai Sushi", "Himarë", urls=src))
        assert out.checks[0].outcome == PLACEHOLDER, url
        assert out.status != WebsiteStatus.WEBSITE_FOUND


async def test_own_site_under_maintenance_is_a_broken_site(catalog):
    """Own domain says '<Name> is under maintenance' – redesign, not 'social only'."""
    page = "<html><title>Lakehouse is under maintenance</title><body>We'll be back soon</body>"
    v = Verifier(Sites({"https://lakehousegdynia.pl/": (200, page)}), catalog.domains)
    inp = _inp("Lakehouse", "Gdynia", phones=["+48600000000"], tlds=["pl", "com.pl", "com"])
    out = await v.verify(inp)
    assert any(c.outcome == MAINTENANCE for c in out.checks)
    assert out.status == WebsiteStatus.WEBSITE_NEEDS_REVIEW and out.dead_site
    assert out.reason == "maintenance"
    assert review_reason(out.status, out.evidence, out.reason) == "dead"


async def test_duplicate_hint_confirms_site(catalog):
    """'Liman Premium Restaurant' (social only) next to 'Liman' with liman.al verified."""
    html = (
        "<html><title>Liman Premium Restaurant - Berat Castle</title><body>"
        + "Restaurant in Berat castle, menu, reservations. " * 20
        + "</body></html>"
    )
    v = Verifier(Sites({"https://liman.al/": (200, html)}), catalog.domains)
    out = await v.verify(
        _inp("Liman Premium Restaurant", "Berat", hints=[("https://liman.al/", "Liman, 86 m")])
    )
    assert out.status == WebsiteStatus.WEBSITE_FOUND
    assert any("podobną firmę obok" in e for e in out.evidence)


async def test_duplicate_hint_without_confirmation_is_likely(catalog):
    html = "<html><title>Welcome</title><body><div id=root></div></body></html>"
    v = Verifier(Sites({"https://liman.al/": (200, html)}), catalog.domains)
    out = await v.verify(
        _inp("Liman Premium Restaurant", "Berat", hints=[("https://liman.al/", "Liman, 86 m")])
    )
    assert out.status == WebsiteStatus.WEBSITE_NEEDS_REVIEW and out.reason == "likely_hint"
    assert "Liman, 86 m" in " ".join(out.evidence)


async def test_generic_names_need_phone_on_guessed_domains(catalog):
    """greengarden.al is a Tirana venue; 'Green Garden' is a generic name."""
    html = (
        "<html><title>Green Garden Restorant</title><body>"
        + "Restorant, pishinë, sallon dasmash. " * 20
        + "</body></html>"
    )
    inp = _inp("Green Garden", "Shkodër")
    v = Verifier(Sites({"https://greengarden.al/": (200, html)}), catalog.domains)
    c = await v.check_url("https://greengarden.al/", inp, "domain_probe")
    assert c.outcome not in (VERIFIED, LIKELY)
    # Even naming our town is not enough for a generic name unless the title is the exact name.
    in_town = html.replace("</body>", "Shkodër</body>")
    v = Verifier(Sites({"https://greengarden.al/": (200, in_town)}), catalog.domains)
    assert (await v.check_url("https://greengarden.al/", inp, "domain_probe")).outcome not in (
        VERIFIED,
        LIKELY,
    )
    html_phone = html.replace("</body>", "Tel +355 69 111 1111</body>")
    v = Verifier(Sites({"https://greengarden.al/": (200, html_phone)}), catalog.domains)
    assert (await v.check_url("https://greengarden.al/", inp, "domain_probe")).outcome == VERIFIED


async def test_redirect_to_new_domain_is_found(catalog):
    html = (
        "<html><title>Hotel Vento Berat</title><body>" + "Hotel in Berat. " * 30 + "</body></html>"
    )

    class Redirecting:
        async def fetch(self, url, max_redirects=5, timeout_s=None, user_agent=None):
            return FetchResult(
                url=url,
                final_url="https://hotelvento.com/",
                status=200,
                content_type="text/html",
                text=html,
                redirects=["https://hotelvento.com/"],
            )

    v = Verifier(Redirecting(), catalog.domains)
    src = [{"kind": "official", "url": "http://vento-old.al/", "host": "vento-old.al"}]
    out = await v.verify(_inp("Hotel Vento", "Berat", urls=src))
    assert out.status == WebsiteStatus.WEBSITE_FOUND
    assert out.website_url == "https://hotelvento.com/"
    assert out.checks[0].signals["redirects"] == ["https://hotelvento.com/"]


async def test_rejected_domains_are_never_checked_again(catalog):
    html = (
        "<html><title>Santorini Residence Vlorë</title><body>"
        + "Rooms Vlorë. " * 30
        + "</body></html>"
    )
    f = Sites({"https://santorini.al/": (200, html)})
    out = await Verifier(f, catalog.domains).verify(
        _inp("Fast food - piceri Santorini", "Vlorë", rejected=["santorini.al"])
    )
    assert all(u.split("/")[2] != "santorini.al" for u, _ in f.calls)
    assert out.status != WebsiteStatus.WEBSITE_NEEDS_REVIEW


def test_quality_signals_are_captured(catalog):
    from app.verification.page import analyze_page

    html = (
        "<html><head><title>Restorant Veranda</title>"
        '<meta name="generator" content="WordPress 5.2"></head>'
        "<body>Restorant Veranda © 2019 Tiranë</body></html>"
    )
    sig = analyze_page(html, "Restorant Veranda", ["Tiranë"], [], [], [])
    assert sig.copyright_year == 2019 and not sig.viewport
    assert sig.generator.startswith("WordPress")


def test_onet_zumi_error_page_is_a_directory(catalog):
    from app.verification.urls import UrlClassifier

    c = UrlClassifier(catalog.domains).classify(
        "http://aktualizacja.onet.pl/zumi/4597490,zglos_blad.html"
    )
    assert c.kind == "directory"


def test_no_dns_probes_do_not_change_social_status():
    inp = _inp("Mexican", "Berat")
    out = classify(
        [UrlCheck("domain_probe", "https://mexican.al/", NO_DNS)], inp, True, False, True
    )
    assert out.status == WebsiteStatus.SOCIAL_MEDIA_ONLY and out.reason is None


async def test_town_name_is_not_identity_in_any_process(catalog):
    """Regression: berat.al ('Visit Berat') was confirmed for 'Grill House Berat' because town
    names were generic only inside an ingest job, not in the reverify CLI."""
    from app.pipeline.normalize import core_tokens
    from app.services import build_services

    svc = build_services(catalog=catalog)
    try:
        assert core_tokens("Grill House Berat") == []
        html = "<html><title>Visit Berat</title><body>" + "Berat restaurants hotels. " * 30
        v = Verifier(Sites({"https://berat.al/": (200, html + "</body></html>")}), catalog.domains)
        c = await v.check_url(
            "https://berat.al/", _inp("Grill House Berat", "Berat"), "domain_probe"
        )
        assert c.outcome != VERIFIED
    finally:
        await svc.aclose()


async def test_registrar_and_bare_dot_com_pages_are_not_the_business_site(catalog):
    cases = [
        (
            "Anchor Seafood Restaurant",
            "https://anchor.com/",
            "<html><title>Coming Soon</title><body><h1>Anchor</h1>Coming soon</body></html>",
        ),
        (
            "Pizza Place Durres",
            "http://place.al/",
            "<html><title>Under Construction - place.al</title>"
            "<body>under construction</body></html>",
        ),
    ]
    for name, url, html in cases:
        c = await Verifier(Sites({url: (200, html)}), catalog.domains).check_url(
            url, _inp(name, "Durrës"), "domain_probe"
        )
        assert c.outcome != MAINTENANCE, (name, c.outcome)


async def test_blocked_bare_word_dot_com_is_not_a_probable_site(catalog):
    challenge = "<html><title>Just a moment...</title></html>"
    c = await Verifier(Sites({"https://mulino.com/": (403, challenge)}), catalog.domains).check_url(
        "https://mulino.com/", _inp("Mulino Beach", "Ksamil"), "domain_probe"
    )
    assert c.outcome == BLOCKED and not c.signals["strong_domain"]


async def test_site_in_another_country_is_not_likely(catalog):
    class ToItaly:
        async def fetch(self, url, max_redirects=5, timeout_s=None, user_agent=None):
            return FetchResult(
                url=url,
                final_url="https://www.barcorona.it",
                status=200,
                content_type="text/html",
                text="<html><title>Bar Corona</title><body><div id=root></div></body></html>",
            )

    c = await Verifier(ToItaly(), catalog.domains).check_url(
        "https://barcorona.com/", _inp("Bar Restaurant Corona", "Durrës"), "domain_probe"
    )
    assert c.outcome not in (LIKELY, VERIFIED)


async def test_listing_words_are_not_identity(catalog):
    """Regression: for-rent.al (a Tirana property portal) matched 'Rooms for rent - Sarande'."""
    from app.pipeline.normalize import core_tokens

    assert core_tokens("Rooms for rent - Sarande") in ([], ["sarande"])
    html = (
        "<html><title>Apartment for rent in Tirana-Albania Properties</title><body>"
        + "Apartments for rent in Sarande and Tirana. " * 20
        + "</body></html>"
    )
    c = await Verifier(Sites({"https://for-rent.al/": (200, html)}), catalog.domains).check_url(
        "https://for-rent.al/", _inp("Rooms for rent - Sarande", "Sarandë"), "domain_probe"
    )
    assert c.outcome != VERIFIED


async def test_listed_site_survives_one_dns_failure(catalog):
    """Regression: a listed site turned 'dead' after one transient resolver failure."""
    html = "<html><title>Beton - Betoniarnie Kelomix</title><body>Kelomix Gdynia</body></html>"

    class FlakyDns:
        calls = 0

        async def fetch(self, url, max_redirects=5, timeout_s=None, user_agent=None):
            FlakyDns.calls += 1
            if FlakyDns.calls == 1:
                return FetchResult(url=url, error="dns_error")
            return FetchResult(
                url=url, final_url=url, status=200, content_type="text/html", text=html
            )

    c = await Verifier(FlakyDns(), catalog.domains).check_url(
        "https://kelomixbetoniarnie.pl/",
        _inp("Kelomix", "Gdynia", tlds=["pl", "com"]),
        "source_url",
    )
    assert c.outcome == VERIFIED


async def test_previously_confirmed_site_that_now_fails_is_dead_not_social(catalog):
    """liriohotel.al was confirmed, then started answering 500 'Database Error'."""

    class Broken:
        async def fetch(self, url, max_redirects=5, timeout_s=None, user_agent=None):
            if "liriohotel.al" in url:
                return FetchResult(
                    url=url,
                    final_url=url,
                    status=500,
                    content_type="text/html",
                    text="<title>Database Error</title>",
                )
            return FetchResult(url=url, error="dns_error")

    inp = _inp("Lirio hotel vlore", "Vlorë")
    inp.known_url = "https://liriohotel.al/"
    inp.known_confirmed = True
    out = await Verifier(Broken(), catalog.domains).verify(inp)
    assert (
        out.status == WebsiteStatus.WEBSITE_NEEDS_REVIEW and out.dead_site and out.reason == "dead"
    )
