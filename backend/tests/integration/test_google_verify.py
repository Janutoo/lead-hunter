"""Google Places verification (mocked API – NOT live-tested). Strict storage: only place_id."""

import contextlib

import httpx
import pytest
import respx
from sqlalchemy import text

from app.integrations.google_places import match_place
from app.verification.safe_fetch import FetchResult
from tests.conftest import APP_HEADERS as H
from tests.conftest import app_test_client

TEXT_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS = "https://places.googleapis.com/v1/places/ChIJ_TEST_PLACE_0001"
SITE = "https://marlenhotel-marker.example/"


def place(
    pid="ChIJ_TEST_PLACE_0001",
    name="Marlen Premium Hotel",
    lat=39.8720,
    lon=20.0080,
    types=("lodging", "hotel"),
    address="Rruga Butrinti GOOGLE_ADDRESS_MARKER, Sarandë",
):
    return {
        "id": pid,
        "displayName": {"text": name},
        "formattedAddress": address,
        "location": {"latitude": lat, "longitude": lon},
        "types": list(types),
        "businessStatus": "OPERATIONAL",
        "googleMapsUri": "https://maps.google.com/?cid=777",
    }


class SitePage:
    """Our own fetch of the Google-listed site (SSRF-safe fetcher replaced)."""

    def __init__(self, html=None, status=200):
        self.html = html or (
            "<html><title>Home - MARLEN PREMIUM HOTEL</title><body>Best hotel "
            "in Saranda. Tel +355 69 248 1691</body></html>"
        )
        self.status = status

    async def fetch(self, url, max_redirects=5, timeout_s=None, user_agent=None):
        return FetchResult(
            url=url, final_url=url, status=self.status, content_type="text/html", text=self.html
        )

    async def aclose(self):
        pass


@contextlib.contextmanager
def app_client(tmp_path, monkeypatch, key="g-key"):
    from app import db

    with app_test_client(tmp_path, monkeypatch, GOOGLE_PLACES_API_KEY=key) as c:
        c.app.state.services.verifier.fetcher = SitePage()
        yield c, c.app, db


def add_lead(db, **kw):
    from app.models import Business

    data = dict(
        name="Marlen Premium Hotel",
        name_normalized="marlen premium hotel",
        country_code="AL",
        city="Sarandë",
        location_key="al-sarande",
        category_key="hotels",
        lat=39.8721,
        lon=20.0081,
        phone_e164="+355692481691",
        phones=[
            {
                "e164": "+355692481691",
                "national": "069 248 1691",
                "type": "mobile",
                "raw": "x",
                "region": "AL",
                "source": "osm",
            }
        ],
        urls=[],
        socials={"facebook": "https://facebook.com/marlen"},
        providers=["osm"],
        website_status="SOCIAL_MEDIA_ONLY",
        absence_evidence_level="probe",
        lead_score=69,
        lead_status="NOWY",
        notes="moja notatka",
        website_evidence=[],
    )
    data.update(kw)
    with db.get_sessionmaker()() as s:
        b = Business(**data)
        s.add(b)
        s.commit()
        return b.id


def dump(db) -> str:
    out = ""
    with db.get_engine().connect() as conn:
        for (t,) in conn.execute(text("select name from sqlite_master where type='table'")):
            for row in conn.execute(text(f'select * from "{t}"')):
                out += " ".join(str(v) for v in row) + "\n"
    return out


def lead(db, bid):
    from app.models import Business

    with db.get_sessionmaker()() as s:
        return s.get(Business, bid)


def mock_google(m, places, details=None, details_status=200):
    m.route(host="testserver").pass_through()
    m.post(TEXT_URL).mock(return_value=httpx.Response(200, json={"places": places}))
    m.get(DETAILS).mock(return_value=httpx.Response(details_status, json=details or {}))


def test_google_site_confirmed_live_but_nothing_google_derived_is_stored(tmp_path, monkeypatch):
    """Regression 1: Google lists a working website. Shown live; only place_id persists;
    status, score and URL stay unchanged until the user records a manual verdict."""
    with (
        app_client(tmp_path, monkeypatch) as (c, app, db),
        respx.mock(assert_all_called=False) as m,
    ):
        bid = add_lead(db)
        mock_google(
            m,
            [place()],
            {
                "id": "ChIJ_TEST_PLACE_0001",
                "websiteUri": SITE,
                "internationalPhoneNumber": "+355 69 248 1691",
                "googleMapsUri": "https://maps.google.com/?cid=777",
                "businessStatus": "OPERATIONAL",
            },
        )
        r = c.post(f"/api/leads/{bid}/google-check", headers=H)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["decision"] == "confident"
        assert body["website"]["verdict"] == "confirmed" and body["website"]["url"] == SITE
        assert body["place"]["phone_match"] is True
        b = lead(db, bid)
        assert b.google_place_id == "ChIJ_TEST_PLACE_0001" and b.google_checked_at
        assert b.website_status == "SOCIAL_MEDIA_ONLY" and b.lead_score == 69
        assert b.website_url is None
        d = dump(db)
        for marker in (
            "marlenhotel-marker",
            "GOOGLE_ADDRESS_MARKER",
            "cid=777",
            "+355 69 248 1691",
            "MARLEN PREMIUM HOTEL",
        ):
            assert marker not in d, marker
        # The user's manual verdict from Google Maps: status changes, the URL is NOT stored.
        r = c.post(
            f"/api/leads/{bid}/website/verdict",
            headers=H,
            json={"verdict": "has_site", "source": "google_maps", "url": SITE},
        )
        assert r.status_code == 200, r.text
        b = lead(db, bid)
        assert b.website_status == "WEBSITE_FOUND" and b.manual_verdict == "has_site"
        assert b.website_url is None and b.manual_url is None
        assert b.lead_score < 69 and b.opportunity_type == "none"
        assert b.notes == "moja notatka" and b.lead_status == "NOWY"
        assert "marlenhotel-marker" not in dump(db)


def test_without_key_google_is_409_and_everything_else_works(tmp_path, monkeypatch):
    """Regression 2."""
    with app_client(tmp_path, monkeypatch, key="") as (c, app, db):
        bid = add_lead(db)
        assert c.post(f"/api/leads/{bid}/google-check", headers=H).status_code == 409
        assert c.post("/api/google/bulk", headers=H, json={"ids": [bid]}).status_code == 409
        assert c.get("/api/catalog").json()["capabilities"]["google_live"] is False
        assert c.get("/api/google/quota").json()["enabled"] is False
        assert c.get(f"/api/leads/{bid}").status_code == 200
        assert c.get("/api/leads?view=contact").status_code == 200


def test_no_website_uri_leaves_status_unchanged(tmp_path, monkeypatch):
    """Regression 7."""
    with (
        app_client(tmp_path, monkeypatch) as (c, app, db),
        respx.mock(assert_all_called=False) as m,
    ):
        bid = add_lead(db)
        mock_google(m, [place()], {"id": "ChIJ_TEST_PLACE_0001"})
        body = c.post(f"/api/leads/{bid}/google-check", headers=H).json()
        assert body["website"]["verdict"] == "none"
        b = lead(db, bid)
        assert b.website_status == "SOCIAL_MEDIA_ONLY" and b.lead_score == 69


def test_facebook_website_uri_is_not_a_found_site(tmp_path, monkeypatch):
    """Regression 8."""
    with (
        app_client(tmp_path, monkeypatch) as (c, app, db),
        respx.mock(assert_all_called=False) as m,
    ):
        bid = add_lead(db)
        mock_google(
            m,
            [place()],
            {"id": "ChIJ_TEST_PLACE_0001", "websiteUri": "https://www.facebook.com/marlenhotel"},
        )
        body = c.post(f"/api/leads/{bid}/google-check", headers=H).json()
        assert body["website"]["kind"] == "social" and body["website"]["verdict"] == "profile"
        assert lead(db, bid).website_status == "SOCIAL_MEDIA_ONLY"


def test_wrong_candidate_is_ambiguous_and_needs_a_pick(tmp_path, monkeypatch):
    """Regression 4: name matches but the place is 2 km away and a different kind of place."""
    with (
        app_client(tmp_path, monkeypatch) as (c, app, db),
        respx.mock(assert_all_called=False) as m,
    ):
        bid = add_lead(db)
        mock_google(
            m,
            [
                place(lat=39.8900, lon=20.0300),
                place(
                    pid="ChIJ_TEST_PLACE_0002",
                    name="Marlen Beauty",
                    types=("beauty_salon", "store"),
                ),
            ],
        )
        body = c.post(f"/api/leads/{bid}/google-check", headers=H).json()
        assert body["decision"] in ("ambiguous", "none")
        assert body["website"] is None
        b = lead(db, bid)
        assert b.google_place_id is None and b.website_status == "SOCIAL_MEDIA_ONLY"
        assert not m.routes[2].called  # no Place Details call without a confident match


def test_quota_exhausted_is_429_without_any_change(tmp_path, monkeypatch):
    """Regression 11."""
    monkeypatch.setenv("GOOGLE_TEXT_MONTHLY_QUOTA", "0")
    with (
        app_client(tmp_path, monkeypatch) as (c, app, db),
        respx.mock(assert_all_called=False) as m,
    ):
        bid = add_lead(db)
        mock_google(m, [place()])
        r = c.post(f"/api/leads/{bid}/google-check", headers=H)
        assert r.status_code == 429
        b = lead(db, bid)
        assert b.google_checked_at is None and b.website_status == "SOCIAL_MEDIA_ONLY"


def test_google_5xx_changes_nothing(tmp_path, monkeypatch):
    """Regression 12."""
    with (
        app_client(tmp_path, monkeypatch) as (c, app, db),
        respx.mock(assert_all_called=False) as m,
    ):
        bid = add_lead(db)
        m.route(host="testserver").pass_through()
        m.post(TEXT_URL).mock(return_value=httpx.Response(503))
        assert c.post(f"/api/leads/{bid}/google-check", headers=H).status_code == 502
        b = lead(db, bid)
        assert b.google_checked_at is None and b.google_place_id is None
        assert b.website_status == "SOCIAL_MEDIA_ONLY" and b.lead_score == 69


def test_bulk_is_capped_and_only_confident_matches_get_details(tmp_path, monkeypatch):
    with (
        app_client(tmp_path, monkeypatch) as (c, app, db),
        respx.mock(assert_all_called=False) as m,
    ):
        ids = [add_lead(db) for _ in range(2)]
        mock_google(m, [place()], {"id": "ChIJ_TEST_PLACE_0001"})
        assert (
            c.post("/api/google/bulk", headers=H, json={"ids": ids * 13}).status_code == 422
        )  # 26 > 25
        r = c.post("/api/google/bulk", headers=H, json={"ids": ids})
        assert r.status_code == 200 and len(r.json()["items"]) == 2
        q = c.get("/api/google/quota?n=25").json()
        assert q["sku"]["google_text_pro"]["used"] == 2
        assert q["sku"]["google_details_ent"]["used"] == 2
        # A stored place_id skips the (billed) Text Search on the next check.
        assert c.post(f"/api/leads/{ids[0]}/google-check", headers=H).json()["decision"] == "stored"
        q = c.get("/api/google/quota?n=25").json()
        assert q["sku"]["google_text_pro"]["used"] == 2
        assert q["sku"]["google_details_ent"]["used"] == 3
        assert q["sku"]["google_text_pro"]["needed"] == 25


def test_similar_names_do_not_match():
    """Regression 3: 'Luna' restaurant is not 'Luna Travel' next door."""
    m = match_place(
        [place(name="Luna Travel", types=("travel_agency",))],
        "Luna",
        39.8721,
        20.0081,
        "hospitality",
        generic=True,
    )
    assert m.decision != "confident"


def test_exact_name_close_by_is_confident():
    m = match_place(
        [place()], "Marlen Premium Hotel", 39.8721, 20.0081, "hospitality", "Rruga Butrinti 9701"
    )
    assert m.decision == "confident" and m.best.place_id == "ChIJ_TEST_PLACE_0001"


def test_two_close_namesakes_are_ambiguous():
    m = match_place(
        [place(), place(pid="ChIJ_TEST_PLACE_0002", lat=39.8722, lon=20.0082)],
        "Marlen Premium Hotel",
        39.8721,
        20.0081,
        "hospitality",
    )
    assert m.decision == "ambiguous" and len(m.candidates) == 2


@pytest.mark.parametrize(
    "verdict,url,code",
    [
        ("has_site", "https://www.facebook.com/x", 422),
        ("has_site", None, 422),
    ],
)
def test_manual_verdict_validation(tmp_path, monkeypatch, verdict, url, code):
    with app_client(tmp_path, monkeypatch) as (c, app, db):
        bid = add_lead(db)
        r = c.post(
            f"/api/leads/{bid}/website/verdict",
            headers=H,
            json={"verdict": verdict, "url": url, "source": "website"},
        )
        assert r.status_code == code
