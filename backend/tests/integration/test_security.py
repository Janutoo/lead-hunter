"""Request-guard tests over EVERY registered API route (the app has no login by design)."""

import re


def _routes(app):
    # FastAPI 0.14x mounts routers lazily; the OpenAPI schema lists every real endpoint.
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            yield method.upper(), path


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


def test_no_login_routes():
    from app.main import app

    paths = {p for _, p in _routes(app)}
    assert not any(p.startswith("/api/auth") for p in paths)


def test_every_mutation_requires_app_header(client):
    checked = 0
    for method, path in _routes(client.app):
        if method == "GET":
            continue
        r = client.request(method, _concrete(path), json={})
        assert r.status_code == 403, f"{method} {path} -> {r.status_code}"
        checked += 1
    assert checked > 15  # guard: the enumeration really covered the API


def test_reads_work_without_login(client):
    assert client.get("/api/health").json() == {"ok": True}
    assert client.get("/api/leads").status_code == 200


def test_query_inputs_are_bounded(client):
    assert client.get("/api/leads", params={"page_size": 100000}).status_code == 422
    assert client.get("/api/leads", params={"q": "x" * 1000}).status_code == 422
    assert client.get("/api/leads", params={"sort": "name; drop table"}).status_code == 200
