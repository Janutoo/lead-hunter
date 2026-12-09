"""Website verification: checks + a pure classification step.

Two kinds of confidence are kept apart:
- website_found_confidence: how sure we are a found URL is the business's official site;
- absence_evidence_level: how hard we looked when nothing was found (never proof of absence).
"""

import asyncio
import re
from dataclasses import dataclass, field

from app.catalog.loader import DomainLists
from app.models import EvidenceLevel, WebsiteStatus
from app.phone import national_digits
from app.pipeline.normalize import core_tokens, fold, normalize_name
from app.verification.page import (
    analyze_page,
    is_bot_challenge,
    name_in_domain,
    title_is_bare_domain,
)
from app.verification.probe import candidate_domains
from app.verification.safe_fetch import FetchResult, SafeFetcher
from app.verification.urls import UrlClassifier, canonicalize_url, host_of

VERIFIED = "verified"
REACHABLE = "reachable"
BLOCKED = "blocked"
DEAD = "dead"
PLACEHOLDER = "placeholder"
REDIRECT_SOCIAL = "redirect_social"
REDIRECT_DIRECTORY = "redirect_directory"
UNSAFE = "unsafe"
PARTIAL = "partial"
NO_MATCH = "no_match"
NO_DNS = "no_dns"
TIMEOUT = "timeout"
LIKELY = "likely"  # a site that very probably belongs to the business, but unconfirmed
HIJACKED = "hijacked"  # the domain now serves gambling/SEO spam
MAINTENANCE = "maintenance"  # the business's own site, currently "under maintenance"
_DEAD_OUTCOMES = (DEAD, NO_DNS, PLACEHOLDER, HIJACKED)
# Honest crawler identification for the single retry of a blocked or slow site.
RETRY_USER_AGENT = (
    "Mozilla/5.0 (compatible; LeadHunter/0.2; +https://github.com/Janutoo/lead-hunter)"
)
_SHELL_TEXT = 200  # visible characters below which a page is an app shell / unreadable


# Words that show a page is about the right *kind* of business (folded, prefix match).
TYPE_WORDS = {
    "hospitality": [
        "restaurant",
        "restorant",
        "ristorante",
        "restauracja",
        "menu",
        "pizza",
        "food",
        "ushqim",
        "bar",
        "cafe",
        "kafe",
        "hotel",
        "room",
        "dhom",
        "apartment",
        "apartament",
        "booking",
        "rezerv",
        "reserv",
        "beach",
        "plazh",
        "guest",
        "nocleg",
        "tour",
        "boat",
        "rent",
        "car",
        "dive",
        "travel",
    ],
    "local_services": [
        "uslug",
        "usług",
        "budow",
        "remont",
        "oferta",
        "realizacj",
        "montaz",
        "instal",
        "serwis",
        "warsztat",
        "firma",
        "naprawa",
        "wykonczen",
        "dach",
        "hydraul",
        "elektry",
        "sprzat",
        "salon",
        "fryzj",
        "kosmet",
        "transport",
        "mebl",
        "stolar",
        "produkc",
        "service",
        "repair",
        "construction",
    ],
}


@dataclass
class VerifyInput:
    name: str
    city: str | None
    city_aliases: list[str]
    phones: list[str]
    urls: list[dict]  # business.urls entries
    tlds: list[str]
    has_address: bool = False
    group: str | None = None
    other_places: list[str] = field(default_factory=list)  # other towns in the country
    # Verified sites of near-identical businesses next door (open duplicate candidates):
    # (url, "Liman, 86 m").
    hints: list[tuple[str, str]] = field(default_factory=list)
    rejected_domains: list[str] = field(default_factory=list)  # user said "not this business"
    known_url: str | None = None  # our current candidate site: re-checked patiently first
    known_confirmed: bool = False  # ...and we confirmed it as this business's site before


@dataclass
class UrlCheck:
    method: str  # source_url | domain_probe | duplicate_hint | brave_search
    url: str
    outcome: str
    final_url: str | None = None
    http_status: int | None = None
    signals: dict = field(default_factory=dict)
    free_builder: bool = False


@dataclass
class VerifyOutput:
    status: str
    found_confidence: float | None
    evidence_level: str | None
    website_url: str | None
    free_builder: bool
    dead_site: bool
    checks: list[UrlCheck]
    evidence: list[str]
    # Structured reason (likely | likely_hint | likely_blocked | dead | maintenance | unchecked |
    # blocked_domain) for WEBSITE_NEEDS_REVIEW; None otherwise.
    reason: str | None = None
    quality: dict | None = None  # quality signals of a found site, from our own fetch


_OUTCOME_PL = {
    VERIFIED: "potwierdzona (nazwa lub telefon na stronie)",
    REACHABLE: "działa, bez jednoznacznego potwierdzenia nazwy",
    BLOCKED: "istnieje, ale blokuje automatyczne sprawdzenie",
    DEAD: "nie działa",
    PLACEHOLDER: "strona parkingowa, wygasła lub w budowie",
    REDIRECT_SOCIAL: "przekierowuje do mediów społecznościowych",
    REDIRECT_DIRECTORY: "przekierowuje do katalogu/portalu",
    UNSAFE: "zablokowana ze względów bezpieczeństwa",
    TIMEOUT: "nie odpowiada w wyznaczonym czasie (może działać wolno)",
    LIKELY: "prawdopodobnie strona tej firmy (nazwa w tytule), wymaga sprawdzenia",
    HIJACKED: "domena przejęta (spam hazardowy), to nie jest już strona firmy",
    MAINTENANCE: "strona firmy w budowie lub w przerwie technicznej",
    NO_DNS: "domena nie istnieje (brak DNS)",
    PARTIAL: "pasująca nazwa, brak dodatkowego potwierdzenia",
    NO_MATCH: "inna firma lub brak dopasowania",
}


class Verifier:
    def __init__(
        self,
        fetcher: SafeFetcher,
        domains: DomainLists,
        probe_enabled: bool = True,
        probe_max: int = 12,
    ):
        self.fetcher = fetcher
        self.domains = domains
        self.classifier = UrlClassifier(domains)
        self.probe_enabled = probe_enabled
        self.probe_max = probe_max
        self.generic_names = {re.sub(r"[^a-z0-9]", "", fold(n)) for n in domains.generic_names}

    def is_generic(self, name: str) -> bool:
        """Names too common for a guessed domain to be evidence ('Luna', 'Panorama')."""
        core = core_tokens(name)
        joined = "".join(core)
        if not joined:
            return True
        return joined in self.generic_names or all(t in self.generic_names for t in core)

    # ---- single URL ---------------------------------------------------------------------
    async def _fetch_with_fallback(self, url: str, patient: bool = False) -> FetchResult:
        res = await self.fetcher.fetch(url)
        if res.error == "dns_error" and patient:
            # A listed site's DNS can fail transiently under load; one failure is not "dead".
            await asyncio.sleep(1.5)
            res = await self.fetcher.fetch(url)
        if res.error == "timeout" and patient:
            # Slow small-business hosting is common; a timeout is not proof the site is down.
            res = await self.fetcher.fetch(url, timeout_s=20)
        if patient and res.status in (500, 502, 504):
            await asyncio.sleep(1.5)
            again = await self.fetcher.fetch(url, timeout_s=20)
            if not again.error:
                res = again
        if res.error in ("tls_error", "connect_error", "timeout") and url.startswith("https://"):
            alt = await self.fetcher.fetch("http://" + url[len("https://") :])
            if not alt.error:
                return alt
        elif res.error in ("tls_error", "connect_error") and url.startswith("http://"):
            alt = await self.fetcher.fetch("https://" + url[len("http://") :])
            if not alt.error:
                return alt
        if res.status in (403, 429, 503) or res.error == "timeout":
            # Shared hosting often rate-limits bursts. One later retry with an honest crawler
            # identification; a site that still refuses stays "blocked", never "dead".
            await asyncio.sleep(1.0)
            retry = await self.fetcher.fetch(
                url, timeout_s=25 if res.error == "timeout" else 15, user_agent=RETRY_USER_AGENT
            )
            if not retry.error and (res.error or (retry.status or 999) < 400):
                return retry
        return res

    def _assess(self, res: FetchResult, inp: VerifyInput, method: str) -> UrlCheck:
        """Decide what one fetched URL tells us about the business's website."""
        check = UrlCheck(
            method=method,
            url=res.url,
            outcome=DEAD,
            final_url=res.final_url,
            http_status=res.status,
        )
        if res.error:
            return _error_check(check, res)
        final = res.final_url or res.url
        fc = self.classifier.classify(final)
        check.free_builder = fc.free_builder
        if res.redirects:
            check.signals["redirects"] = list(res.redirects[:5])
        if fc.kind in ("social", "directory"):
            check.outcome = REDIRECT_SOCIAL if fc.kind == "social" else REDIRECT_DIRECTORY
            return check
        dom = _DomainFacts.of(inp, final, generic=self.is_generic(inp.name))
        if res.status in (401, 403, 429, 503):
            return _blocked_check(check, res, dom)
        if res.status is None or res.status >= 400:
            check.outcome = DEAD
            return check
        if not res.text:
            check.outcome = REACHABLE if method == "source_url" else NO_MATCH
            return check
        sig = analyze_page(
            res.text,
            inp.name,
            [c for c in [inp.city, *inp.city_aliases] if c],
            [national_digits(p) for p in inp.phones],
            self.domains.placeholder_markers,
            self.domains.spam_markers,
        )
        check.signals.update(
            sig.to_dict(), domain_match=dom.domain_match, https=final.startswith("https://")
        )
        if sig.spam and not sig.phone_match:
            check.outcome = HIJACKED
        elif sig.parked:
            check.outcome = PLACEHOLDER
        elif method == "source_url":
            check.outcome = _judge_source_page(sig, dom)
        else:
            page = _PageFacts.of(sig, res.text, inp, dom, final)
            check.signals.update(page.signals(dom))
            check.outcome = _judge_guessed_page(sig, dom, page)
        return check

    async def check_url(self, url: str, inp: VerifyInput, method: str) -> UrlCheck:
        known = bool(inp.known_url) and host_of(url) == host_of(inp.known_url)
        res = await self._fetch_with_fallback(url, patient=method == "source_url" or known)
        return self._assess(res, inp, method)

    # ---- full verification --------------------------------------------------------------
    async def verify(self, inp: VerifyInput) -> VerifyOutput:
        officials, socials, directories = [], [], []
        for u in inp.urls:
            # Re-classify with the current lists: a portal added later is no longer "official".
            kind = u["kind"]
            if kind == "official" and u.get("url"):
                kind = self.classifier.classify(u["url"]).kind
            {"official": officials, "social": socials, "directory": directories}[kind].append(u)
        checks: list[UrlCheck] = []
        rejected = {d.lower() for d in inp.rejected_domains}
        seen_hosts: set[str] = set(rejected)
        for u in officials[:3]:
            if u["host"] in seen_hosts:
                continue
            seen_hosts.add(u["host"])
            c = await self.check_url(u["url"], inp, "source_url")
            c.free_builder = c.free_builder or u.get("free_builder", False)
            checks.append(c)
        if not any(c.outcome in (VERIFIED, REACHABLE) for c in checks):
            for url, label in inp.hints[:2]:
                host = host_of(url)
                if host in seen_hosts:
                    continue
                seen_hosts.add(host)
                c = await self.check_url(url, inp, "duplicate_hint")
                c.signals["hint"] = label
                checks.append(c)

        known = inp.known_url and host_of(inp.known_url)
        if (
            known
            and known not in seen_hosts
            and not any(c.outcome in (VERIFIED, REACHABLE) for c in checks)
        ):
            seen_hosts.add(known)
            c = await self.check_url(inp.known_url, inp, "domain_probe")
            c.signals["known_site"] = inp.known_confirmed
            checks.append(c)

        probe_ran = False
        if not any(c.outcome in (VERIFIED, REACHABLE) for c in checks) and self.probe_enabled:
            probe_ran = True
            for domain in candidate_domains(
                inp.name, inp.city, inp.tlds, self.probe_max, inp.city_aliases
            ):
                if domain in seen_hosts:
                    continue
                seen_hosts.add(domain)
                c = await self.check_url(f"https://{domain}/", inp, "domain_probe")
                checks.append(c)
                if c.outcome == VERIFIED:
                    break
        return classify(checks, inp, bool(socials), bool(directories), probe_ran)

    async def verify_search_candidates(self, inp: VerifyInput, urls: list[str]) -> list[UrlCheck]:
        """Check URLs returned by a search API (transient) with the strict rules."""
        checks: list[UrlCheck] = []
        for raw in urls:
            url = canonicalize_url(raw)
            if not url:
                continue
            if self.classifier.classify(url).kind != "official":
                continue
            if host_of(url) in {d.lower() for d in inp.rejected_domains}:
                continue
            c = await self.check_url(url, inp, "brave_search")
            checks.append(c)
            if c.outcome == VERIFIED or len(checks) >= 5:
                break
        return checks


_GOOGLE_LISTING = ("google.com", "goo.gl", "g.page", "maps.app.goo.gl")


def is_google_listing(host: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in _GOOGLE_LISTING)


def site_quality(c: UrlCheck) -> dict | None:
    """Quality signals of a found site from OUR fetch (used for redesign scoring)."""
    sig = c.signals or {}
    if "viewport" not in sig:
        return {"free_builder": c.free_builder} if c.free_builder else None
    return {
        "https": bool(sig.get("https")),
        "viewport": bool(sig.get("viewport")),
        "copyright_year": sig.get("copyright_year"),
        "generator": sig.get("generator"),
        "free_builder": c.free_builder,
        "unreadable": sig.get("text_length", 0) < _SHELL_TEXT,
    }


def _error_check(check: UrlCheck, res: FetchResult) -> UrlCheck:
    if res.error == "unsafe":
        check.outcome = UNSAFE
        check.signals = {"error": res.text}
    else:
        check.outcome = {"dns_error": NO_DNS, "timeout": TIMEOUT}.get(res.error, DEAD)
        check.signals = {"error": res.error}
    return check


@dataclass
class _DomainFacts:
    """What the final URL's domain says about the business, before reading the page."""

    host: str
    core: list[str]  # distinctive name tokens
    joined: str  # core tokens glued together, as they would appear in a domain
    generic: bool  # a common name ("Luna", "Panorama") that many businesses share
    domain_match: bool  # the distinctive name is in the domain
    country_tld: bool  # e.g. .pl / .com.pl for a Polish lead
    specific_domain: bool
    foreign: bool  # a two-letter TLD of another country

    @classmethod
    def of(cls, inp: VerifyInput, final_url: str, generic: bool) -> "_DomainFacts":
        host = host_of(final_url)
        core = core_tokens(inp.name)
        joined = "".join(core)
        country_tld = any(host.endswith("." + t) for t in inp.tlds if t != "com")
        label = re.sub(r"[^a-z0-9]", "", host.split(".")[0])
        tld = host.rsplit(".", 1)[-1]
        return cls(
            host=host,
            core=core,
            joined=joined,
            generic=generic,
            domain_match=name_in_domain(inp.name, host),
            country_tld=country_tld,
            # A bare dictionary word on .com (mulino.com, tetova.com) is almost always someone
            # else's site.
            specific_domain=country_tld or label != joined,
            foreign=len(tld) == 2 and tld not in {t.rsplit(".", 1)[-1] for t in inp.tlds},
        )

    @property
    def long_name(self) -> bool:
        return len(self.joined) >= 6 or len(self.core) >= 2


def _blocked_check(check: UrlCheck, res: FetchResult, dom: _DomainFacts) -> UrlCheck:
    # The server answers, so the domain is alive. It counts as a lead's probable site only when
    # the domain carries the full distinctive (non-generic) name.
    check.outcome = BLOCKED
    check.signals.update(
        challenge=is_bot_challenge(res.text),
        strong_domain=dom.domain_match
        and not dom.generic
        and dom.specific_domain
        and not dom.foreign
        and dom.long_name
        # tetova.com -> tetovanews.info: a redirect elsewhere is someone else's site.
        and host_of(res.url) == dom.host,
    )
    return check


def _judge_source_page(sig, dom: _DomainFacts) -> str:
    """A URL the map data gave us: the name or phone on the page is enough."""
    identity = sig.name_in_head or sig.phone_match or (dom.domain_match and sig.name_in_body)
    if identity:
        return MAINTENANCE if sig.maintenance and sig.text_length < 600 else VERIFIED
    return PLACEHOLDER if sig.placeholder else REACHABLE


@dataclass
class _PageFacts:
    """Evidence read from a guessed or searched page."""

    exact_title: bool  # the title is exactly the full multi-word name ("Pasta te Tavor")
    distinctive: bool
    type_match: bool  # the page uses words of the business type (menu, rooms, ...)
    unreadable: bool  # JS app shell: content cannot be inspected
    type_in_title: bool
    other_town: bool  # the page names another town and not ours
    bare_domain: bool  # the title is just the domain name
    name_in_own_title: bool  # the name is in the title once the domain itself is removed

    @classmethod
    def of(cls, sig, text: str, inp: VerifyInput, dom: _DomainFacts, final_url: str):
        full_name = normalize_name(inp.name)
        exact_title = (
            len(full_name.split()) >= 2
            and len(full_name) >= 8
            and normalize_name(sig.title) == full_name
        )
        words = TYPE_WORDS.get(inp.group or "", [])
        page_f = fold(text[:200_000])
        unreadable = sig.text_length < _SHELL_TEXT
        title_f = fold(sig.title)
        title_words = re.findall(r"[a-z0-9]+", title_f)
        others = [fold(p) for p in inp.other_places]
        # Registrar pages ("Under Construction - place.al") only repeat the domain.
        title_wo_domain = set(re.findall(r"[a-z0-9]+", title_f.replace(fold(dom.host), " ")))
        return cls(
            exact_title=exact_title,
            distinctive=not dom.generic
            and (dom.long_name or (len(dom.joined) >= 5 and dom.country_tld) or exact_title),
            type_match=not words or any(w in page_f for w in words),
            unreadable=unreadable,
            # Short words (bar, car) must match whole words: "carmen" is not a car rental.
            type_in_title=any(
                (t == w) if len(w) <= 3 else t.startswith(w) for t in title_words for w in words
            ),
            other_town=not sig.city_match
            and (
                any(p in title_f for p in others)
                or (not unreadable and any(p in page_f for p in others))
            ),
            bare_domain=title_is_bare_domain(sig.title, host_of(final_url)),
            name_in_own_title=bool(dom.core) and all(t in title_wo_domain for t in dom.core),
        )

    def signals(self, dom: _DomainFacts) -> dict:
        return {
            "type_match": self.type_match,
            "unreadable": self.unreadable,
            "type_in_title": self.type_in_title,
            "other_town": self.other_town,
            "generic_name": dom.generic,
            "foreign_tld": dom.foreign,
        }


def _judge_guessed_page(sig, dom: _DomainFacts, page: _PageFacts) -> str:
    """A URL we guessed or found by search needs stronger proof than a source URL.

    The domain was built from the name, so a name match alone is not independent evidence
    (sunset.com is not "Sunset" in our town). A phone confirms; otherwise a distinctive name,
    the town and the business type must all agree.
    """
    if dom.foreign and not sig.phone_match:
        # barcorona.com -> barcorona.it: a namesake in another country.
        return PARTIAL if sig.name_in_head else NO_MATCH
    # Generic names ("Luna", "Panorama"): only a phone match, or the exact full name as the
    # title of a country-domain page that names our town, is enough.
    generic_ok = dom.generic and page.exact_title and dom.country_tld and sig.city_match
    named = sig.name_in_head or (dom.domain_match and sig.name_in_body)
    if sig.phone_match or (
        named
        and sig.city_match
        and (page.distinctive or generic_ok)
        and page.type_match
        and not page.other_town
    ):
        return VERIFIED
    if (
        sig.maintenance
        and sig.text_length < 600
        and page.name_in_own_title
        and page.distinctive
        and dom.domain_match
        and dom.specific_domain
        and not page.other_town
    ):
        # "<Name> is under maintenance" on the business's own domain: the site exists but does
        # not work – a redesign opportunity, not "no website".
        return MAINTENANCE
    if sig.placeholder or page.bare_domain:
        return PLACEHOLDER
    unreadable_but_plausible = page.unreadable and (
        dom.country_tld or page.type_in_title or page.exact_title
    )
    if (
        sig.name_in_head
        and page.distinctive
        and not page.other_town
        and (sig.city_match or unreadable_but_plausible)
    ):
        # The full distinctive name is the title and nothing contradicts it: the page names the
        # same town, or it is a JS shell we cannot read on the country's own domain / titled
        # with the business type ("Corvetta Hotel"). A READABLE page that never mentions our
        # town is a namesake elsewhere, not a likely site.
        return LIKELY
    if sig.name_in_head or sig.name_partial:
        return PARTIAL
    return NO_MATCH


def _outcome_pl(c: UrlCheck) -> str:
    return _OUTCOME_PL.get(c.outcome, c.outcome)


def _signal(c: UrlCheck, key: str):
    return (c.signals or {}).get(key)


class _Decision:
    """Turns the collected URL checks into one website status, step by step.

    Each step returns a result when it can decide, or None to let the next step try. Steps run
    from the strongest evidence (a confirmed site) to the weakest (nothing found).
    """

    def __init__(
        self, checks: list[UrlCheck], inp: VerifyInput, search_ran: bool, probe_ran: bool
    ) -> None:
        self.checks = checks
        self.inp = inp
        self.search_ran = search_ran
        self.evidence: list[str] = []
        by_method = {
            m: [c for c in checks if c.method == m]
            for m in ("source_url", "domain_probe", "duplicate_hint", "brave_search")
        }
        self.src = by_method["source_url"]
        self.probes = by_method["domain_probe"]
        self.hints = by_method["duplicate_hint"]
        self.searched = by_method["brave_search"]
        if search_ran:
            self.level = EvidenceLevel.SEARCH
        elif probe_ran and self.probes:
            self.level = EvidenceLevel.PROBE
        else:
            self.level = EvidenceLevel.SOURCES

    # ---- results -------------------------------------------------------------------------
    def found(self, c: UrlCheck, conf: float) -> VerifyOutput:
        return VerifyOutput(
            status=WebsiteStatus.WEBSITE_FOUND,
            found_confidence=conf,
            evidence_level=None,
            website_url=c.final_url or c.url,
            free_builder=c.free_builder,
            dead_site=False,
            checks=self.checks,
            evidence=self.evidence,
            quality=site_quality(c),
        )

    def status(
        self, status: str, dead: bool = False, url: str | None = None, reason: str | None = None
    ) -> VerifyOutput:
        return VerifyOutput(
            status=status,
            found_confidence=None,
            evidence_level=self.level,
            website_url=url,
            free_builder=False,
            dead_site=dead,
            checks=self.checks,
            evidence=self.evidence,
            reason=reason,
        )

    def review(self, note: str, url: str | None, reason: str, dead: bool = False):
        self.evidence.append(note)
        return self.status(WebsiteStatus.WEBSITE_NEEDS_REVIEW, dead=dead, url=url, reason=reason)

    # ---- steps ---------------------------------------------------------------------------
    def confirmed_site(self) -> VerifyOutput | None:
        for c in self.src:
            self.evidence.append(f"Strona ze źródła {host_of(c.url)}: {_outcome_pl(c)}")
        for outcome, conf in ((VERIFIED, 0.9), (REACHABLE, 0.7)):
            hit = next((c for c in self.src if c.outcome == outcome), None)
            if hit:
                return self.found(hit, conf)
        c = next(
            (c for c in self.hints + self.probes + self.searched if c.outcome == VERIFIED), None
        )
        if not c:
            return None
        if c.method == "duplicate_hint":
            self.evidence.append(
                f"Znaleziono stronę przez podobną firmę obok "
                f"({c.signals.get('hint')}): {host_of(c.url)} (potwierdzona)"
            )
            return self.found(c, 0.8)
        how = "wyszukiwarkę" if c.method == "brave_search" else "sprawdzenie domen"
        self.evidence.append(f"Znaleziono stronę przez {how}: {host_of(c.url)} (potwierdzona)")
        return self.found(c, 0.8 if c.method == "domain_probe" else 0.75)

    def describe_search(self) -> None:
        def listed(cs: list[UrlCheck]) -> str:
            return ", ".join(f"{host_of(c.url)} ({_outcome_pl(c)})" for c in cs[:3])

        if self.probes:
            resolved = [c for c in self.probes if c.outcome != NO_DNS]
            self.evidence.append(
                f"Sprawdzono {len(self.probes)} prawdopodobnych domen: "
                + (listed(resolved) if resolved else "brak dopasowania")
            )
        if self.search_ran:
            self.evidence.append(
                "Wyszukiwarka (Brave): "
                + (listed(self.searched) if self.searched else "brak oficjalnej strony w wynikach")
            )

    def likely_site(self) -> VerifyOutput | None:
        likely = [
            c
            for c in self.probes + self.searched
            if c.outcome == LIKELY
            or (_signal(c, "known_site") and c.outcome in (PARTIAL, BLOCKED, TIMEOUT))
        ]
        if likely:
            c = likely[0]
            why = (
                "wcześniej potwierdzona, teraz bez pełnego potwierdzenia"
                if _signal(c, "known_site")
                else "nazwa w tytule strony"
            )
            return self.review(
                f"Prawdopodobna strona firmy: {host_of(c.url)} ({why}) – "
                "sprawdź ręcznie przed kontaktem",
                c.final_url or c.url,
                "likely",
            )
        c = next((c for c in self.hints if c.outcome in (LIKELY, PARTIAL, NO_MATCH, BLOCKED)), None)
        if c:
            return self.review(
                f"Prawdopodobna strona firmy: podobna firma obok ({c.signals.get('hint')}) ma "
                f"stronę {host_of(c.url)} – sprawdź ręcznie, czy to ta sama firma",
                c.final_url or c.url,
                "likely_hint",
            )
        return None

    def unverifiable_site(self) -> VerifyOutput | None:
        blocked_src = [c for c in self.src if c.outcome == BLOCKED]
        if blocked_src and _signal(blocked_src[0], "strong_domain"):
            c = blocked_src[0]
            return self.review(
                f"Prawdopodobna strona firmy: {host_of(c.url)} ze źródła działa, ale blokuje "
                "automatyczne sprawdzenie – sprawdź ręcznie",
                c.url,
                "likely_blocked",
            )
        c = next((c for c in self.src if c.outcome in (BLOCKED, TIMEOUT)), None)
        if c:
            return self.review(
                "Strona może istnieć, ale nie udało się jej automatycznie sprawdzić",
                c.url,
                "unchecked",
            )
        c = next(
            (c for c in self.probes if c.outcome == BLOCKED and _signal(c, "strong_domain")), None
        )
        if c:
            return self.review(
                f"Domena {host_of(c.url)} istnieje, ale blokuje automatyczne sprawdzenie – "
                "sprawdź ręcznie, czy to strona firmy",
                c.url,
                "blocked_domain",
            )
        return None

    def broken_site(self) -> VerifyOutput | None:
        dead = [c for c in self.src if c.outcome in (*_DEAD_OUTCOMES, MAINTENANCE)]
        if dead:
            return self.review(
                "Podana strona nie działa – firma może potrzebować nowej strony",
                dead[0].url,
                "dead",
                dead=True,
            )
        # The site we confirmed last time now fails even after patient retries.
        c = next(
            (
                c
                for c in self.probes
                if _signal(c, "known_site")
                and c.outcome in (DEAD, NO_DNS, PLACEHOLDER, HIJACKED, MAINTENANCE)
            ),
            None,
        )
        if c:
            return self.review(
                f"Wcześniej potwierdzona strona {host_of(c.url)} teraz nie działa "
                f"({_outcome_pl(c)}) – firma może potrzebować nowej strony",
                c.url,
                "dead",
                dead=True,
            )
        c = next((c for c in self.probes if c.outcome == MAINTENANCE), None)
        if c:
            return self.review(
                f"Znaleziona strona firmy {host_of(c.url)} nie działa (w budowie lub "
                "przerwa techniczna) – firma może potrzebować nowej strony",
                c.url,
                "maintenance",
                dead=True,
            )
        return None

    def no_site(self, has_social: bool, has_directory: bool) -> VerifyOutput:
        urls = self.inp.urls
        if any(u["kind"] == "directory" and is_google_listing(u.get("host") or "") for u in urls):
            self.evidence.append("Źródło podaje tylko wizytówkę Google – sprawdź stronę w Google")
        if has_social or any(c.outcome == REDIRECT_SOCIAL for c in self.src):
            self.evidence.append(
                "Nie odnaleziono oficjalnej strony; firma ma profil w mediach społecznościowych"
            )
            return self.status(WebsiteStatus.SOCIAL_MEDIA_ONLY)
        if has_directory or any(c.outcome == REDIRECT_DIRECTORY for c in self.src):
            self.evidence.append(
                "Nie odnaleziono oficjalnej strony; firma widnieje tylko w katalogach"
            )
            return self.status(WebsiteStatus.DIRECTORY_ONLY)
        if not self.inp.phones and not self.inp.has_address:
            self.evidence.append("Za mało danych, aby ocenić obecność w internecie")
            return self.status(WebsiteStatus.INSUFFICIENT_DATA)
        self.evidence.append("Nie odnaleziono oficjalnej strony internetowej")
        return self.status(WebsiteStatus.NO_WEBSITE_DISCOVERED)


def classify(
    checks: list[UrlCheck],
    inp: VerifyInput,
    has_social: bool,
    has_directory: bool,
    probe_ran: bool,
    search_ran: bool = False,
) -> VerifyOutput:
    """Pure decision from collected checks. Fully unit-tested."""
    d = _Decision(checks, inp, search_ran=search_ran, probe_ran=probe_ran)
    found = d.confirmed_site()
    if found:
        return found
    d.describe_search()
    return (
        d.likely_site()
        or d.unverifiable_site()
        or d.broken_site()
        or d.no_site(has_social, has_directory)
    )


# Structured review reasons → the three groups the UI, scoring and exports use.
REASON_GROUP = {
    "likely": "likely",
    "likely_hint": "likely",
    "likely_blocked": "likely",
    "dead": "dead",
    "maintenance": "dead",
    "unchecked": "unchecked",
    "blocked_domain": "unchecked",
}


def review_reason(status: str, evidence: list[str] | None, reason: str | None = None) -> str | None:
    """Why a lead needs manual review: 'likely' (probable site found), 'dead' (listed site does
    not work) or 'unchecked' (site did not answer). Single source of truth for UI, messages,
    scoring and exports. Uses the structured reason when stored, else the evidence text
    (leads verified before Website Verification 2.0)."""
    if status != WebsiteStatus.WEBSITE_NEEDS_REVIEW:
        return None
    if reason in REASON_GROUP:
        return REASON_GROUP[reason]
    text = " ".join(evidence or [])
    if "Prawdopodobna strona" in text:
        return "likely"
    if "nie działa" in text:
        return "dead"
    return "unchecked"


EVIDENCE_LABELS = {
    EvidenceLevel.NONE: "Nie sprawdzono",
    EvidenceLevel.SOURCES: "Tylko dane źródłowe (słaba przesłanka)",
    EvidenceLevel.PROBE: "Źródła + sprawdzenie domen (ograniczona weryfikacja)",
    EvidenceLevel.SEARCH: "Źródła + domeny + wyszukiwarka (średnia przesłanka)",
    EvidenceLevel.MANUAL: "Potwierdzone ręcznie",
}


def confidence_label(
    status: str,
    found_conf: float | None,
    level: str | None,
    evidence: list[str] | None = None,
    reason: str | None = None,
) -> str:
    if status == WebsiteStatus.WEBSITE_FOUND and found_conf is not None:
        if found_conf >= 0.85:
            return "Wysoka – strona potwierdzona"
        if found_conf >= 0.7:
            return "Średnia – strona ze źródła działa"
        return "Niska"
    if status == WebsiteStatus.NOT_CHECKED:
        return "Nie sprawdzono"
    if status == WebsiteStatus.WEBSITE_NEEDS_REVIEW:
        return {
            "likely": "Prawdopodobnie ma stronę – sprawdź ręcznie",
            "dead": "Podana strona nie działa – sprawdź ręcznie",
            "unchecked": "Strona nie odpowiada – sprawdź ręcznie",
        }[review_reason(status, evidence, reason)]
    return EVIDENCE_LABELS.get(level or EvidenceLevel.NONE, "Brak danych")
