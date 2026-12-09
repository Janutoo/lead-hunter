"""FastAPI application: API + in-process job worker (+ scheduler). Run with ONE worker process."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes import api, public
from app.config import get_settings
from app.i18n import LangMiddleware, request_lang, tr
from app.migrate import upgrade_db
from app.services import build_services
from app.worker.queue import JobWorker

log = logging.getLogger("leadhunter")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    upgrade_db()
    svc = build_services(settings)
    app.state.services = svc
    worker = JobWorker(svc)
    if settings.worker_enabled:
        worker.start()
    app.state.worker = worker
    scheduler = None
    if settings.scheduler_enabled:
        from app.worker.scheduler import Scheduler

        scheduler = Scheduler(svc, worker)
        scheduler.start()
    app.state.scheduler = scheduler
    yield
    if scheduler:
        await scheduler.stop()
    await worker.stop()
    await svc.aclose()


app = FastAPI(
    title="Lead Hunter",
    version="0.1.0",
    lifespan=lifespan,
    redoc_url=None,
    docs_url=None if get_settings().environment == "production" else "/api/docs",
    openapi_url=None if get_settings().environment == "production" else "/api/openapi.json",
)


@app.exception_handler(Exception)
async def unhandled(request: Request, _exc: Exception) -> JSONResponse:
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    detail = tr("Wewnętrzny błąd serwera", request_lang(request.scope))
    return JSONResponse({"detail": detail}, status_code=500)


app.add_middleware(LangMiddleware)
app.include_router(public)
app.include_router(api)
