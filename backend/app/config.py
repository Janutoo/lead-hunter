"""Application settings, validated at startup. Optional keys simply disable features."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
    )

    # Core
    data_dir: Path = BACKEND_DIR / "data"
    database_url: str | None = None
    environment: str = "development"
    log_level: str = "INFO"

    # Outbound HTTP identity (required by OSM/Nominatim usage policies)
    http_user_agent: str = "LeadHunter/0.1 (+https://github.com/Janutoo/lead-hunter)"

    # Name used in outreach drafts ("I run <sender_name>, a studio ...")
    sender_name: str = "My Studio"

    # OpenStreetMap
    osm_provider: str = "overpass"  # overpass | extract (future)
    overpass_endpoints: str = (
        "https://overpass-api.de/api/interpreter,https://overpass.private.coffee/api/interpreter"
    )
    overpass_min_interval_s: float = 5.0
    overpass_daily_budget: int = 150
    overpass_cache_ttl_h: int = 24 * 7
    overpass_timeout_s: int = 90

    # Overture Maps
    overture_enabled: bool = True
    overture_release: str | None = None  # None = latest from STAC catalog
    overture_min_confidence: float = 0.3
    overture_refresh_days: int = 35

    # Website verification
    verify_concurrency: int = 8
    verify_per_host: int = 2
    verify_timeout_s: float = 8.0
    verify_max_bytes: int = 1_000_000
    domain_probe_enabled: bool = True
    domain_probe_max_candidates: int = 12
    strict_provider_storage: bool = False

    # Brave (optional)
    brave_api_key: SecretStr | None = None
    brave_monthly_quota: int = 900
    brave_max_per_job: int = 50
    brave_recheck_days: int = 60
    brave_min_score: int = 60

    # Google Places (optional, live lookup only)
    google_places_api_key: SecretStr | None = None
    google_monthly_quota: int = 900  # Place Details Enterprise (1 000 free per month)
    google_text_monthly_quota: int = 4500  # Text Search Pro (5 000 free per month)
    google_bulk_max: int = 25

    # AI (optional)
    ai_provider_draft: str = "none"  # anthropic | openai | openrouter | ollama | none
    ai_provider_offer: str = "none"
    ai_model_draft: str | None = None
    ai_model_offer: str | None = None
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    ollama_base_url: str = "http://localhost:11434/v1"
    ai_monthly_budget_usd: float | None = None

    # Google Sheets (optional)
    google_sheets_credentials_json: str | None = None

    # Automation
    smart_freshness_days: int = 14
    scheduler_enabled: bool = True
    worker_enabled: bool = True

    cors_origins: str = Field(default="http://localhost:3000")

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{self.data_dir / 'leadhunter.db'}"

    @property
    def overpass_endpoint_list(self) -> list[str]:
        return [e.strip() for e in self.overpass_endpoints.split(",") if e.strip()]

    @property
    def brave_enabled(self) -> bool:
        return bool(self.brave_api_key and self.brave_api_key.get_secret_value())

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_places_api_key and self.google_places_api_key.get_secret_value())

    def ensure_dirs(self) -> None:
        for sub in ("", "cache/overpass", "overture", "exports"):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
