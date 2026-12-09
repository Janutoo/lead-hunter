"""API tests against a temporary database (no external network)."""

import contextlib

from tests.conftest import APP_HEADERS as H


def test_csrf_header_required_for_mutations(client):
    r = client.post(
        "/api/jobs",
        json={"country": "AL", "locations": ["al-ksamil"], "industries": ["restaurants"]},
    )
    assert r.status_code == 403


def test_job_validation_and_creation(client):
    bad = client.post(
        "/api/jobs",
        headers=H,
        json={"country": "AL", "locations": ["pl-gdansk"], "industries": ["restaurants"]},
    )
    assert bad.status_code == 422
    r = client.post(
        "/api/jobs",
        headers=H,
        json={
            "country": "AL",
            "locations": ["al-ksamil"],
            "industries": ["restaurants"],
            "providers": [],
            "verify": False,
        },
    )
    assert r.status_code == 201
    job_id = r.json()["id"]
    got = client.get(f"/api/jobs/{job_id}").json()
    assert got["params"]["country"] == "AL"
    assert got["location_labels"] == ["Ksamil"]


def test_leads_flow_with_ingested_fixture(client):
    import json
    from pathlib import Path

    from app.catalog.loader import get_catalog
    from app.db import get_sessionmaker
    from app.pipeline.upsert import IngestContext, ingest
    from app.providers.overpass import element_to_raw
    from app.verification.urls import UrlClassifier

    cat = get_catalog()
    ctx = IngestContext(
        cat.countries["AL"],
        cat.location("al-ksamil"),
        cat.industry("restaurants"),
        UrlClassifier(cat.domains),
    )
    data = json.loads(
        (Path(__file__).parent.parent / "fixtures" / "overpass_sample_restaurants.json").read_text()
    )
    with get_sessionmaker()() as s:
        for el in data["elements"][:30]:
            raw = element_to_raw(el)
            if raw:
                ingest(s, raw, ctx)
        s.commit()
    page = client.get("/api/leads", params={"view": "all", "country": "AL"}).json()
    assert page["total"] > 10
    lead = page["items"][0]
    assert lead["reviews_count"] is None and lead["rating"] is None  # never fabricated
    detail = client.get(f"/api/leads/{lead['id']}").json()
    assert detail["sources"][0]["provider"] == "osm"
    r = client.patch(
        f"/api/leads/{lead['id']}",
        headers=H,
        json={"lead_status": "WARTO_SKONTAKTOWAC", "notes": "Sprawdzić menu"},
    )
    assert r.json()["lead_status"] == "WARTO_SKONTAKTOWAC"
    t = client.get(f"/api/leads/{lead['id']}/template-draft", params={"language": "sq"}).json()
    assert lead["name"] in t["body"]
    exp = client.post("/api/exports", headers=H, json={"format": "xlsx", "ids": [lead["id"]]})
    assert exp.status_code == 200 and exp.headers["x-export-count"] == "1"
    acts = client.get(f"/api/leads/{lead['id']}").json()["activities"]
    assert {a["type"] for a in acts} >= {"status_change", "note", "exported"}
    stats = client.get("/api/stats").json()
    assert stats["metrics"]["discovered"] > 10


def test_schedules_crud_and_tick(client):
    bad = client.post(
        "/api/schedules",
        headers=H,
        json={
            "name": "x",
            "cron": "not a cron at all",
            "job_params": {"country": "AL", "industries": ["restaurants"], "smart": True},
        },
    )
    assert bad.status_code == 422
    r = client.post(
        "/api/schedules",
        headers=H,
        json={
            "name": "Albania codziennie",
            "cron": "0 6 * * *",
            "job_params": {"country": "AL", "industries": ["restaurants"], "smart": True},
        },
    )
    assert r.status_code == 201, r.text
    sch = r.json()
    assert sch["next_run_at"] and len(sch["location_labels"]) >= 6
    # A due schedule creates exactly one job, and does not stack while it is queued.
    from datetime import UTC, datetime, timedelta

    from app.db import get_sessionmaker
    from app.models import DiscoveryJob, Schedule
    from app.worker.scheduler import Scheduler

    f = get_sessionmaker()
    with f() as s:
        s.get(Schedule, sch["id"]).next_run_at = datetime.now(UTC) - timedelta(minutes=1)
        s.commit()
    svc = client.app.state.services
    created = Scheduler(svc, None).tick()
    assert len(created) == 1
    with f() as s:
        s.get(Schedule, sch["id"]).next_run_at = datetime.now(UTC) - timedelta(minutes=1)
        job = s.get(DiscoveryJob, created[0])
        job.status = "queued"
        s.commit()
    assert Scheduler(svc, None).tick() == []
    off = client.patch(f"/api/schedules/{sch['id']}", headers=H, json={"enabled": False}).json()
    assert off["enabled"] is False


def test_ai_draft_and_offer_with_fake_provider(client, monkeypatch):
    import json as _json

    from app.ai import service
    from app.ai.base import AIResult
    from app.db import get_sessionmaker
    from app.models import AIUsage, Business

    seen = {}

    class Fake:
        name = "anthropic"

        async def generate(self, *, model, system, user, max_tokens, purpose, json_schema=None):
            seen[purpose] = (system, user, model)
            text = (
                _json.dumps(
                    {
                        k: ([] if v["type"] == "array" else "x")
                        for k, v in json_schema["properties"].items()
                    }
                )
                if json_schema
                else "Përshëndetje! Test."
            )
            return AIResult(
                text=text, input_tokens=1000, output_tokens=200, model=model, provider="anthropic"
            )

    monkeypatch.setattr(service, "get_provider", lambda settings, provider: Fake())
    monkeypatch.setenv("AI_PROVIDER_DRAFT", "anthropic")
    monkeypatch.setenv("AI_PROVIDER_OFFER", "anthropic")
    from app import config

    config.get_settings.cache_clear()
    client.app.state.services.settings = config.get_settings()

    with get_sessionmaker()() as s:
        b = Business(
            name="Mr.Crabs",
            name_normalized="mr crabs",
            country_code="AL",
            city="Ksamil",
            location_key="al-ksamil",
            category_key="restaurants",
            website_status="SOCIAL_MEDIA_ONLY",
            socials={"facebook": "https://facebook.com/1"},
            phone_e164="+355696702494",
            phones=[],
            urls=[],
            providers=["osm"],
        )
        s.add(b)
        s.commit()
        bid = b.id
    r = client.post(f"/api/leads/{bid}/ai-draft", headers=H, json={"language": "sq"})
    assert r.status_code == 200, r.text
    assert r.json()["model"] == "claude-haiku-5-5"  # cheap default for drafts
    system, user, _ = seen["draft"]
    facts = _json.loads(user.split("Fact sheet:\n", 1)[1])
    # The model never receives rating/review data, and the website rule is the hedged one.
    assert not {"rating", "reviews", "review_count"} & set(facts)
    assert "Never state that the business has no website" in system
    r = client.post(f"/api/leads/{bid}/ai-offer", headers=H, json={"language": "en"})
    assert r.status_code == 200, r.text
    assert seen["offer"][2] == "claude-sonnet-5-5"
    assert set(r.json()["offer"]) >= {"summary", "sections", "to_verify"}
    with get_sessionmaker()() as s:
        usage = s.query(AIUsage).all()
        assert len(usage) == 2 and all(u.est_cost_usd > 0 for u in usage)
    st = client.get("/api/ai/settings").json()
    assert st["month_cost_usd"] > 0


def test_ai_unconfigured_returns_clear_error(client):
    from app.db import get_sessionmaker
    from app.models import Business

    with get_sessionmaker()() as s:
        b = Business(
            name="X",
            name_normalized="x",
            country_code="AL",
            city="Ksamil",
            website_status="NO_WEBSITE_DISCOVERED",
            phones=[],
            urls=[],
            socials={},
            providers=["osm"],
        )
        s.add(b)
        s.commit()
        bid = b.id
    r = client.post(f"/api/leads/{bid}/ai-draft", headers=H, json={"language": "pl"})
    assert r.status_code == 502 and "nie jest skonfigurowany" in r.json()["detail"]


async def test_interrupted_job_is_requeued_not_cancelled(tmp_path, monkeypatch):
    """A server shutdown mid-job must not look like a user cancellation."""
    import asyncio

    from sqlalchemy.orm import sessionmaker

    from app.catalog.loader import get_catalog
    from app.db import Base, make_engine
    from app.models import DiscoveryJob, JobStatus
    from app.pipeline import runner
    from app.pipeline.runner import JobParams, create_job
    from app.services import build_services
    from app.worker.queue import JobWorker

    engine = make_engine(f"sqlite:///{tmp_path / 'j.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    svc = build_services(factory=factory)
    with factory() as s:
        job = create_job(
            s,
            JobParams(country="AL", locations=["al-ksamil"], industries=["restaurants"]),
            get_catalog(),
        )
        s.commit()
        jid = job.id

    async def hang(ctx, params):
        await asyncio.sleep(3600)

    monkeypatch.setattr(runner, "_run", hang)
    task = asyncio.create_task(runner.run_job(jid, svc))
    await asyncio.sleep(0.1)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    with factory() as s:
        assert s.get(DiscoveryJob, jid).status == JobStatus.RUNNING
    JobWorker(svc)._requeue_interrupted()
    with factory() as s:
        assert s.get(DiscoveryJob, jid).status == JobStatus.QUEUED
    await svc.aclose()
