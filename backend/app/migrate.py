"""Run Alembic migrations programmatically (used by the CLI and API startup)."""

from alembic.config import Config

from alembic import command
from app.config import BACKEND_DIR, get_settings


def alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", get_settings().db_url)
    return cfg


def upgrade_db() -> None:
    command.upgrade(alembic_config(), "head")
