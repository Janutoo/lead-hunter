"""Brave/Google API output must never be persisted (only our own verification observations)."""

import httpx
import pytest
import respx
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.catalog.loader import get_catalog
from app.config import Settings
from app.db import Base, make_engine
from app.models import Business, DiscoveryJob, WebsiteStatus
from app.pipeline import runner
from app.services import build_services
from app.verification.safe_fetch import FetchResult

MARK_TITLE = "BRAVE_TITLE_MARKER_123"
MARK_SNIPPET = "BRAVE_SNIPPET_MARKER_456"
UNRELATED = "https://brave-only-result.example/"


class PhonePage:
    """Fake fetcher: brisol.al shows the business phone; any other site is unrelated."""

    async def fetch(self, url, max_redirects=5, timeout_s=None, **kw):
        if "brisol" not in url:
            html = "<html><title>Something else</title><body>Unrelated page</body></html>"
            return FetchResult(
                url=url, final_url=url, status=200, content_type="text/html", text=html
            )
        html = "<html><title>Brisol Ksamil</title><body>Tel +355 69 232 6766 Ksamil</body></html>"
        return FetchResult(url=url, final_url=url, status=200, content_type="text/html", text=html)

    async def aclose(self):
        pass


@pytest.mark.parametrize("strict", [False, True])
async def test_brave_results_are_not_persisted(tmp_path, strict):
    engine = make_engine(f"sqlite:///{tmp_path / 'c.db'}")
    import app.models  # noqa: F401

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    settings = Settings(
        data_dir=tmp_path,
        brave_api_key="test-key",
        strict_provider_storage=strict,
        brave_min_score=0,
    )
    svc = build_services(settings=settings, catalog=get_catalog(), factory=factory)
    svc.verifier.fetcher = PhonePage()
    with factory() as s:
        b = Business(
            name="Piceri Brisol",
            name_normalized="piceri brisol",
            country_code="AL",
            city="Ksamil",
            location_key="al-ksamil",
            category_key="restaurants",
            website_status=WebsiteStatus.NO_WEBSITE_DISCOVERED,
            absence_evidence_level="probe",
            phone_e164="+355692326766",
            phones=[
                {
                    "e164": "+355692326766",
                    "national": "+355 69 232 6766",
                    "type": "mobile",
                    "raw": "x",
                    "region": "AL",
                    "source": "osm",
                }
            ],
            urls=[],
            socials={},
            providers=["osm"],
            lead_score=80,
            website_evidence=[],
        )
        job = DiscoveryJob(params={}, counters={})
        s.add_all([b, job])
        s.commit()
        bid, jid = b.id, job.id

    # The unrelated result comes first: it is fetched, rejected, and must leave no URL behind.
    brave_json = {
        "web": {
            "results": [
                {"url": UNRELATED, "title": MARK_TITLE, "description": MARK_SNIPPET},
                {"url": "https://brisol.al/", "title": MARK_TITLE, "description": MARK_SNIPPET},
            ]
        }
    }
    with respx.mock(assert_all_called=False) as m:
        m.get("https://api.search.brave.com/res/v1/web/search").mock(
            return_value=httpx.Response(200, json=brave_json)
        )
        ctx = runner._JobContext(svc, jid)
        await runner._brave_phase(ctx, [bid], "AL")

    with engine.connect() as conn:
        tables = [
            r[0] for r in conn.execute(text("select name from sqlite_master where type='table'"))
        ]
        dump = ""
        for t in tables:
            for row in conn.execute(text(f'select * from "{t}"')):
                dump += " ".join(str(v) for v in row) + "\n"
    assert MARK_TITLE not in dump and MARK_SNIPPET not in dump
    # Only the URL we fetched and confirmed ourselves may be stored – never other result URLs.
    assert UNRELATED not in dump
    with factory() as s:
        b = s.get(Business, bid)
        assert b.website_status == WebsiteStatus.WEBSITE_FOUND
        assert (b.website_url is None) if strict else (b.website_url == "https://brisol.al/")
    await svc.aclose()


def test_sheets_upsert_does_not_duplicate():
    from app.exports.columns import all_columns
    from app.integrations.sheets import sync_rows

    class FakeWs:
        def __init__(self):
            self.rows = []

        def get_all_values(self):
            return [list(r) for r in self.rows]

        def update(self, values, cell):
            idx = int(cell[1:]) - 1
            while len(self.rows) <= idx:
                self.rows.append([])
            self.rows[idx] = [str(v) for v in values[0]]

        def append_rows(self, rows, value_input_option=None):
            self.rows.extend([[str(v) for v in r] for r in rows])

    cat = get_catalog()
    ws = FakeWs()
    bs = [
        Business(
            id=f"id-{i}",
            name=f"Firma {i}",
            name_normalized="f",
            country_code="AL",
            phones=[],
            urls=[],
            socials={},
            providers=["osm"],
            website_status="NOT_CHECKED",
            lead_status="NOWY",
        )
        for i in range(3)
    ]
    assert sync_rows(ws, bs, cat) == {"updated": 0, "appended": 3}
    bs[0].name = "Firma 0 (zmieniona)"
    assert sync_rows(ws, bs, cat) == {"updated": 3, "appended": 0}
    assert len(ws.rows) == 4 and ws.rows[0][0] == all_columns(True)[0].header
    assert ws.rows[1][0] == "Firma 0 (zmieniona)"
