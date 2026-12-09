"""UI language for API responses and exports (Polish by default, English on request).

The engine, the database and the logs keep one canonical language: Polish. Texts are
translated only on the way out, so stored evidence, score explanations and job events written
before a language switch read correctly in either language and no migration is ever needed.

The language comes from the `lang` cookie set by the web app, else from Accept-Language.
`LangMiddleware` sets it for the request and translates every JSON response; exports call
`tr()` directly. Business data (names, addresses, URLs) never matches a catalogue entry, so it
passes through unchanged.
"""

import json
import re
from contextvars import ContextVar
from functools import lru_cache

import yaml

LANGS = ("pl", "en")
LANG_COOKIE = "lang"
_lang: ContextVar[str] = ContextVar("lang", default="pl")


def pick_lang(cookie: str | None, accept_language: str | None) -> str:
    if cookie in LANGS:
        return cookie
    return "pl" if re.match(r"\s*pl\b", accept_language or "", re.I) else "en"


def current_lang() -> str:
    return _lang.get()


def set_lang(lang: str):
    return _lang.set(lang if lang in LANGS else "pl")


# ---- catalogue: Polish -> English (app/catalog/translations_en.yaml) ---------------------


@lru_cache
def _catalogue() -> tuple[dict[str, str], list[tuple[re.Pattern, str]]]:
    from app.catalog.loader import CATALOG_DIR, get_catalog

    with (CATALOG_DIR / "translations_en.yaml").open(encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    exact: dict[str, str] = dict(doc["exact"])
    c = get_catalog()  # industry, country and score-band labels
    for ind in c.industries.values():
        if ind.label_en:
            exact[ind.label_pl] = ind.label_en
            exact[ind.label_pl.lower()] = ind.label_en.lower()
        if ind.group_label_en:
            exact[ind.group_label_pl] = ind.group_label_en
        if ind.note and ind.note_en:
            exact[ind.note] = ind.note_en
    for co in c.countries.values():
        if co.name_en:
            exact[co.name_pl] = co.name_en
    for band in c.scoring.get("bands", []):
        if band.get("label_en"):
            exact[band["label"]] = band["label_en"]
    return exact, [(_compile(pl), en) for pl, en in doc["templates"]]


def _compile(template: str) -> re.Pattern:
    parts = re.split(r"\{(\w+)\}", template)
    rx = "".join(re.escape(p) if i % 2 == 0 else f"(?P<{p}>.+?)" for i, p in enumerate(parts))
    return re.compile(rx, re.S)


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])")
_HOST_LIST = re.compile(r", (?=[\w.-]+\.[a-z]{2,} \()")


def _translate(text: str, depth: int = 0) -> str:
    exact, patterns = _catalogue()
    hit = exact.get(text)
    if hit is not None:
        return hit
    if depth > 3 or len(text) < 3:
        return text
    # Score explanations are sentences; domain lists are "a.pl (outcome, detail), b.pl (…)".
    for splitter in (_SENTENCE_SPLIT, _HOST_LIST):
        parts = splitter.split(text)
        if len(parts) > 1:
            joiner = " " if splitter is _SENTENCE_SPLIT else ", "
            return joiner.join(_translate(p, depth + 1) for p in parts)
    for rx, en in patterns:
        m = rx.fullmatch(text)
        if m:
            return en.format(**{k: _translate(v, depth + 1) for k, v in m.groupdict().items()})
    items = text.split(", ")  # listed items: "free site builder, no HTTPS"
    if len(items) > 1:
        return ", ".join(_translate(i, depth + 1) for i in items)
    return text


def tr(text: str, lang: str | None = None) -> str:
    """Translate one canonical (Polish) text into the request's language."""
    if (lang or _lang.get()) == "pl" or not text:
        return text
    return _translate(text)


# Free-text business and user data: never translated, even if a fragment looks familiar.
_DATA_KEYS = frozenset({"address", "notes", "body", "website_url", "source_url", "maps_url", "url"})


def localize(obj, lang: str | None = None):
    """Translate every string inside a JSON-like value. Dict keys and free-text data fields
    (addresses, notes, URLs, message drafts) are never touched."""
    if (lang or _lang.get()) == "pl":
        return obj
    if isinstance(obj, str):
        return _translate(obj)
    if isinstance(obj, list):
        return [localize(v, "en") for v in obj]
    if isinstance(obj, dict):
        return {k: v if k in _DATA_KEYS else localize(v, "en") for k, v in obj.items()}
    return obj


# ---- ASGI middleware ----------------------------------------------------------------------


def request_lang(scope) -> str:
    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
    cookie = None
    for part in headers.get("cookie", "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == LANG_COOKIE:
            cookie = value
    return pick_lang(cookie, headers.get("accept-language"))


class LangMiddleware:
    """Sets the request language and translates JSON responses when it is not Polish."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        lang = request_lang(scope)
        token = set_lang(lang)
        try:
            if lang == "pl":
                await self.app(scope, receive, send)
            else:
                await self.app(scope, receive, _JsonTranslatingSend(send, lang))
        finally:
            _lang.reset(token)


class _JsonTranslatingSend:
    def __init__(self, send, lang: str):
        self.send, self.lang = send, lang
        self.start: dict | None = None
        self.body = bytearray()

    async def __call__(self, message):
        if message["type"] == "http.response.start":
            ctype = dict(message.get("headers", [])).get(b"content-type", b"")
            if ctype.startswith(b"application/json"):
                self.start = message
                return
        elif message["type"] == "http.response.body" and self.start is not None:
            self.body += message.get("body", b"")
            if message.get("more_body"):
                return
            await self._flush()
            return
        await self.send(message)

    async def _flush(self):
        assert self.start is not None
        try:
            data = localize(json.loads(self.body), self.lang)
            body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        except ValueError:
            body = bytes(self.body)
        headers = [(k, v) for k, v in self.start.get("headers", []) if k != b"content-length"]
        headers.append((b"content-length", str(len(body)).encode()))
        await self.send({**self.start, "headers": headers})
        await self.send({"type": "http.response.body", "body": body})
