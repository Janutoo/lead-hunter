"""Scheduled (automated) discovery runs."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_services
from app.api.serializers import iso, job_dict
from app.pipeline.runner import (
    JobParams,
    create_job,
)
from app.services import Services

router = APIRouter()


class ScheduleIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    cron: str = Field(min_length=9, max_length=100)
    enabled: bool = True
    job_params: JobParams


def _schedule_dict(s, catalog) -> dict:
    p = s.job_params or {}
    return {
        "id": s.id,
        "name": s.name,
        "cron": s.cron,
        "enabled": s.enabled,
        "job_params": p,
        "country_label": catalog.countries[p["country"]].name_pl
        if p.get("country") in catalog.countries
        else p.get("country"),
        "location_labels": [
            catalog.locations[k].name for k in p.get("locations", []) if k in catalog.locations
        ],
        "industry_labels": [
            catalog.industries[k].label_pl
            for k in p.get("industries", [])
            if k in catalog.industries
        ],
        "last_run_at": iso(s.last_run_at),
        "next_run_at": iso(s.next_run_at),
        "last_job_id": s.last_job_id,
    }


@router.get("/schedules")
def list_schedules(db: Session = Depends(get_db), svc: Services = Depends(get_services)) -> dict:
    from app.models import Schedule

    rows = db.scalars(select(Schedule).order_by(Schedule.id)).all()
    return {"items": [_schedule_dict(s, svc.catalog) for s in rows]}


@router.post("/schedules", status_code=201)
def create_schedule(
    body: ScheduleIn, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    from app.models import Schedule
    from app.worker.scheduler import next_run, validate_cron

    try:
        validate_cron(body.cron)
        params = body.job_params.validate_against(svc.catalog)
    except (ValueError, KeyError) as e:
        raise HTTPException(422, str(e).strip("'\"")) from e
    s = Schedule(
        name=body.name,
        cron=body.cron,
        enabled=body.enabled,
        job_kind="smart" if params.smart else "manual",
        job_params=params.model_dump(),
        next_run_at=next_run(body.cron),
    )
    db.add(s)
    db.flush()
    return _schedule_dict(s, svc.catalog)


class SchedulePatch(BaseModel):
    enabled: bool | None = None
    name: str | None = None
    cron: str | None = None


@router.patch("/schedules/{sid}")
def update_schedule(
    sid: int,
    body: SchedulePatch,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    from app.models import Schedule
    from app.worker.scheduler import next_run, validate_cron

    s = db.get(Schedule, sid)
    if s is None:
        raise HTTPException(404, "Nie znaleziono harmonogramu")
    if body.cron:
        try:
            validate_cron(body.cron)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        s.cron = body.cron
        s.next_run_at = next_run(body.cron)
    if body.name:
        s.name = body.name
    if body.enabled is not None:
        s.enabled = body.enabled
        if body.enabled:
            s.next_run_at = next_run(s.cron)
    return _schedule_dict(s, svc.catalog)


@router.delete("/schedules/{sid}")
def delete_schedule(sid: int, db: Session = Depends(get_db)) -> dict:
    from app.models import Schedule

    s = db.get(Schedule, sid)
    if s is not None:
        db.delete(s)
    return {"deleted": sid}


@router.post("/schedules/{sid}/run", status_code=201)
def run_schedule_now(
    sid: int, request: Request, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    from app.models import Schedule

    s = db.get(Schedule, sid)
    if s is None:
        raise HTTPException(404, "Nie znaleziono harmonogramu")
    job = create_job(db, JobParams(**s.job_params), svc.catalog, kind="scheduled", schedule_id=s.id)
    s.last_job_id = job.id
    s.last_run_at = datetime.now(UTC)
    db.commit()
    worker = getattr(request.app.state, "worker", None)
    if worker:
        worker.notify()
    return job_dict(job, svc.catalog)
