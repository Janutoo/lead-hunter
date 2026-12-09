"""URL canonicalization and classification (official / social / directory)."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.catalog.loader import DomainLists

_TRACKING_PARAMS = re.compile(
    r"^(utm_.*|fbclid|gclid|igsh|igshid|mc_.*|ref|ref_src|_rdr|hl|si|mibextid)$", re.I
)


@dataclass(frozen=True)
class ClassifiedUrl:
    url: str
    host: str
    kind: str  # official | social | directory
    free_builder: bool = False
    social_network: str | None = None


def canonicalize_url(raw: str) -> str | None:
    """Normalize a URL-ish string. Returns None for things that cannot be a web URL."""
    if not raw:
        return None
    s = raw.strip().strip("\"'<>")
    if not s or " " in s or "@" in s.split("/")[0]:
        return None
    if s.startswith("//"):
        s = "https:" + s
    if not re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I):
        s = "http://" + s
    parts = urlsplit(s)
    if parts.scheme.lower() not in ("http", "https"):
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or "." not in host:
        return None
    if host.startswith("www."):
        host = host[4:]
    port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not _TRACKING_PARAMS.match(k)])
    path = parts.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), host + port, path, query, ""))


def host_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def social_url_from_handle(network: str, value: str) -> str | None:
    """OSM often stores a handle ('pagename') instead of a URL."""
    v = value.strip()
    if not v:
        return None
    if "://" in v or v.startswith("www.") or "." in v.split("/")[0]:
        return canonicalize_url(v)
    v = v.lstrip("@")
    base = {
        "facebook": "https://facebook.com/",
        "instagram": "https://instagram.com/",
        "tiktok": "https://tiktok.com/@",
    }.get(network)
    return canonicalize_url(base + v) if base else None


class UrlClassifier:
    def __init__(self, domains: DomainLists):
        self.domains = domains
        self.social = [d.lower() for d in domains.social]
        self.directory = [d.lower() for d in domains.directory]
        self.free_builders = [d.lower() for d in domains.free_builders]

    def classify(self, url: str) -> ClassifiedUrl:
        host = host_of(url)
        # Most specific match wins (sites.google.com beats google.com).
        best: tuple[int, str, str] | None = None
        for kind, lst in (
            ("free_builder", self.free_builders),
            ("social", self.social),
            ("directory", self.directory),
        ):
            for d in lst:
                if _matches(host, d) and (best is None or len(d) > best[0]):
                    best = (len(d), kind, d)
        if best is None:
            return ClassifiedUrl(url=url, host=host, kind="official")
        _, kind, domain = best
        if kind == "free_builder":
            return ClassifiedUrl(url=url, host=host, kind="official", free_builder=True)
        if kind == "social":
            network = domain.split(".")[0]
            network = {"fb": "facebook", "instagr": "instagram", "youtu": "youtube"}.get(
                network, network
            )
            return ClassifiedUrl(url=url, host=host, kind="social", social_network=network)
        return ClassifiedUrl(url=url, host=host, kind="directory")


def dedup_key_for_social(url: str) -> str | None:
    """Stable key for a social profile (e.g. facebook.com/12345) used in deduplication."""
    parts = urlsplit(url)
    host = host_of(url)
    path = parts.path.strip("/").lower()
    if not path:
        return None
    if host.endswith("facebook.com") or host in ("fb.com", "fb.me"):
        if path.startswith("profile.php"):
            qs = dict(parse_qsl(parts.query))
            return f"facebook.com/{qs['id']}" if "id" in qs else None
        first = path.split("/")[0]
        if first in ("pages", "pg") and "/" in path:
            segs = [s for s in path.split("/") if s]
            first = segs[-1]
        return f"facebook.com/{first}"
    if host.endswith("instagram.com"):
        return f"instagram.com/{path.split('/')[0]}"
    return f"{host}/{path.split('/')[0]}"
