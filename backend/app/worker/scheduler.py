"""Lightweight cron scheduler: wakes every 60 s and enqueues jobs for due schedules.

Runs inside the single API process (no extra infrastructure). Discovery only – the scheduler
never sends any message to any business.
"""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime

from croniter import croniter
from sqlalchemy import select

from app.db import session_scope
from app.models import DiscoveryJob, JobStatus, Schedule
from app.pipeline.runner import JobParams, create_job
from app.services import Services

log = logging.getLogger(__name__)


def next_run(cron: str, after: datetime | None = None) -> datetime:
    base = after or datetime.now(UTC)
    return croniter(cron, base).get_next(datetime).astimezone(UTC)


def validate_cron(cron: str) -> None:
    if not croniter.is_valid(cron):
        raise ValueError("Niepoprawne wyrażenie cron")


class Scheduler:
    def __init__(self, svc: Services, worker, tick_s: float = 60.0):
        self.svc = svc
        self.worker = worker
        self.tick_s = tick_s
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="scheduler")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    def tick(self, now: datetime | None = None) -> list[str]:
        now = now or datetime.now(UTC)
        created: list[str] = []
        with session_scope(self.svc.factory) as s:
            for sch in s.scalars(select(Schedule).where(Schedule.enabled.is_(True))).all():
                due = sch.next_run_at
                if due is not None and due.tzinfo is None:
                    due = due.replace(tzinfo=UTC)
                if due is None:
                    sch.next_run_at = next_run(sch.cron, now)
                    continue
                if due > now:
                    continue
                # Do not stack runs: skip if the previous job of this schedule is still active.
                if sch.last_job_id:
                    prev = s.get(DiscoveryJob, sch.last_job_id)
                    if prev and prev.status in (JobStatus.QUEUED, JobStatus.RUNNING):
                        sch.next_run_at = next_run(sch.cron, now)
                        continue
                try:
                    params = JobParams(**sch.job_params)
                    job = create_job(
                        s, params, self.svc.catalog, kind="scheduled", schedule_id=sch.id
                    )
                    sch.last_job_id = job.id
                    created.append(job.id)
                    log.info("Schedule %s started job %s", sch.id, job.id)
                except (ValueError, KeyError) as e:
                    log.warning("Schedule %s has invalid params: %s", sch.id, e)
                sch.last_run_at = now
                sch.next_run_at = next_run(sch.cron, now)
        if created and self.worker:
            self.worker.notify()
        return created

    async def _loop(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:  # noqa: BLE001
                log.exception("Scheduler tick failed")
            await asyncio.sleep(self.tick_s)
