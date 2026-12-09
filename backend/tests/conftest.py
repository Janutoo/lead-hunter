import contextlib
import os
from collections.abc import Iterator
from pathlib import Path

# Regression fixtures were recorded in Albania; the bundled catalog ships Poland only.
os.environ.setdefault("CATALOG_EXTRA_DIR", str(Path(__file__).parent / "fixtures" / "catalog"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.catalog.loader import get_catalog  # noqa: E402
from app.db import Base, make_engine  # noqa: E402

# Header the frontend sends on every request; mutations without it are rejected (CSRF guard).
APP_HEADERS = {"X-Requested-With": "leadhunter"}


def _clear_caches() -> None:
    from app import config, db

    config.get_settings.cache_clear()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()


@contextlib.contextmanager
def app_test_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **env: str
) -> Iterator[TestClient]:
    """The real FastAPI app on a temporary database, without the worker and scheduler."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("WORKER_ENABLED", "false")
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    _clear_caches()
    from app.main import app

    try:
        with TestClient(app) as c:
            yield c
    finally:
        _clear_caches()


@pytest.fixture
def client(tmp_path, monkeypatch):
    with app_test_client(tmp_path, monkeypatch) as c:
        yield c


@pytest.fixture
def catalog():
    return get_catalog()


@pytest.fixture
def factory(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    import app.models  # noqa: F401

    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)
