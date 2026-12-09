"""In-process background worker: the discovery_jobs table is the queue (one job at a time)."""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime

from sqlalchemy import select, update

from app.db import session_scope
from app.models import DiscoveryJob, JobStatus
from app.pipeline.runner import run_job
from app.services import Services

log = logging.getLogger(__name__)


class JobWorker:
    def __init__(self, svc: Services, poll_s: float = 1.5):
        self.svc = svc
        self.poll_s = poll_s
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self.current_job_id: str | None = None

    def start(self) -> None:
        self._requeue_interrupted()
        self._task = asyncio.create_task(self._loop(), name="job-worker")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    def notify(self) -> None:
        self._wake.set()

    def _requeue_interrupted(self) -> None:
        """Re-queue jobs left running by a restart (ingest is idempotent, so this is safe)."""
        with session_scope(self.svc.factory) as s:
            s.execute(
                update(DiscoveryJob)
                .where(DiscoveryJob.status.in_([JobStatus.RUNNING, JobStatus.CANCELLING]))
                .values(status=JobStatus.QUEUED, phase=None)
            )

    def _claim(self) -> str | None:
        with session_scope(self.svc.factory) as s:
            job = s.scalar(
                select(DiscoveryJob)
                .where(DiscoveryJob.status == JobStatus.QUEUED)
                .order_by(DiscoveryJob.created_at)
                .limit(1)
            )
            if job is None:
                return None
            if job.cancel_requested:
                job.status = JobStatus.CANCELLED
                job.finished_at = datetime.now(UTC)
                return None
            job.status = JobStatus.RUNNING
            return job.id

    async def _loop(self) -> None:
        while True:
            job_id = self._claim()
            if job_id is None:
                self._wake.clear()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), timeout=self.poll_s)
                continue
            self.current_job_id = job_id
            try:
                await run_job(job_id, self.svc)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 – run_job already records failures
                log.exception("Worker: job %s crashed", job_id)
            finally:
                self.current_job_id = None
