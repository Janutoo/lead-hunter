"""Discovery jobs: start, list, inspect, cancel, resume."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_services
from app.api.serializers import job_dict
from app.models import (
    DiscoveryJob,
    JobBusiness,
    JobEvent,
    JobStatus,
    JobUnit,
)
from app.pipeline.runner import (
    JobParams,
    create_job,
)
from app.services import Services

router = APIRouter()


@router.post("/jobs", status_code=201)
def start_job(
    params: JobParams,
    request: Request,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    try:
        job = create_job(db, params, svc.catalog, kind="smart" if params.smart else "manual")
    except (ValueError, KeyError) as e:
        raise HTTPException(422, str(e).strip("'\"")) from e
    db.commit()
    worker = getattr(request.app.state, "worker", None)
    if worker:
        worker.notify()
    return job_dict(job, svc.catalog)


@router.get("/jobs")
def list_jobs(
    limit: int = Query(30, le=200),
    offset: int = 0,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    total = db.scalar(select(func.count()).select_from(DiscoveryJob))
    jobs = db.scalars(
        select(DiscoveryJob).order_by(DiscoveryJob.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return {"total": total, "items": [job_dict(j, svc.catalog) for j in jobs]}


@router.get("/jobs/{job_id}")
def get_job(
    job_id: str, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    job = db.get(DiscoveryJob, job_id)
    if job is None:
        raise HTTPException(404, "Nie znaleziono zadania")
    units = db.scalars(select(JobUnit).where(JobUnit.job_id == job_id).order_by(JobUnit.id)).all()
    events = db.scalars(
        select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.id.desc()).limit(80)
    ).all()
    return job_dict(job, svc.catalog, units, list(reversed(events)))


@router.post("/jobs/{job_id}/cancel")
def cancel_job(
    job_id: str, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    job = db.get(DiscoveryJob, job_id)
    if job is None:
        raise HTTPException(404, "Nie znaleziono zadania")
    if job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        job.cancel_requested = True
        if job.status == JobStatus.QUEUED:
            job.status = JobStatus.CANCELLED
            job.finished_at = datetime.now(UTC)
        else:
            job.status = JobStatus.CANCELLING
    return job_dict(job, svc.catalog)


@router.post("/jobs/{job_id}/resume", status_code=201)
def resume_job(
    job_id: str,
    request: Request,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    """New job over the locations the previous one did not complete (or that failed)."""
    job = db.get(DiscoveryJob, job_id)
    if job is None:
        raise HTTPException(404, "Nie znaleziono zadania")
    params = JobParams(**job.params)
    done = {
        (u.location_key, u.industry_key)
        for u in db.scalars(
            select(JobUnit).where(
                JobUnit.job_id == job_id, JobUnit.status.in_(["completed", "skipped"])
            )
        )
    }
    remaining = [
        loc for loc in params.locations if any((loc, ind) not in done for ind in params.industries)
    ]
    if not remaining:
        raise HTTPException(409, "Wszystkie lokalizacje zostały już przetworzone")
    params.locations = remaining
    new = create_job(db, params, svc.catalog, kind=job.kind, parent_job_id=job.id)
    db.commit()
    worker = getattr(request.app.state, "worker", None)
    if worker:
        worker.notify()
    return job_dict(new, svc.catalog)


@router.get("/jobs/{job_id}/leads-count")
def job_leads_count(job_id: str, db: Session = Depends(get_db)) -> dict:
    n = db.scalar(select(func.count()).select_from(JobBusiness).where(JobBusiness.job_id == job_id))
    return {"count": n}
