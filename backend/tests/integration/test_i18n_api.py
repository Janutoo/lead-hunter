"""The language switch: the `lang` cookie (or Accept-Language) decides the API's language."""

import csv
import io

from tests.conftest import APP_HEADERS


def _industry_labels(client, **kw) -> set[str]:
    data = client.get("/api/catalog", **kw).json()
    return {i["label"] for g in data["industry_groups"] for i in g["industries"]}


def test_catalog_follows_cookie_then_accept_language(client):
    assert "Restaurants" in _industry_labels(client, headers={"Cookie": "lang=en"})
    assert "Restauracje" in _industry_labels(client, headers={"Cookie": "lang=pl"})
    assert "Restauracje" in _industry_labels(client, headers={"Accept-Language": "pl-PL,pl"})
    assert "Restaurants" in _industry_labels(client, headers={"Accept-Language": "de-DE"})


def test_errors_are_translated(client):
    r = client.get("/api/leads/nope", headers={"Cookie": "lang=en"})
    assert r.status_code == 404 and r.json()["detail"] == "Business not found"
    r = client.get("/api/leads/nope", headers={"Cookie": "lang=pl"})
    assert r.json()["detail"] == "Nie znaleziono firmy"
    r = client.post("/api/jobs", headers={**APP_HEADERS, "Cookie": "lang=en"}, json={})
    assert r.status_code == 422


def test_export_headers_follow_language(client):
    for lang, first in (("en", "Business name"), ("pl", "Nazwa firmy")):
        r = client.post(
            "/api/exports",
            headers={**APP_HEADERS, "Cookie": f"lang={lang}"},
            json={"format": "csv"},
        )
        assert r.status_code == 200
        header = next(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
        assert header[0] == first


def _strings(obj, skip=("locations", "name_local")):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v, skip)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k not in skip:
                yield from _strings(v, skip)


def test_settings_and_catalog_have_no_polish_left(client):
    from tests.unit.test_i18n import POLISH

    for path in ("/api/integrations", "/api/catalog", "/api/stats", "/api/ai/settings"):
        data = client.get(path, headers={"Cookie": "lang=en"}).json()
        left = [s for s in _strings(data) if POLISH.search(s)]
        assert not left, (path, left)
