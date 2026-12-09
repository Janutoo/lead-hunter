"""Provider-neutral AI interface, model/price config and usage accounting."""

from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import AIUsage, AppSetting

PROVIDERS = ("anthropic", "openai", "openrouter", "ollama")
PURPOSES = ("draft", "offer")


class AIError(Exception):
    """User-facing AI failure (message in Polish)."""


@dataclass
class AIResult:
    text: str
    input_tokens: int
    output_tokens: int
    model: str
    provider: str


class AIProvider(Protocol):
    name: str

    async def generate(
        self,
        *,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        purpose: str,
        json_schema: dict | None = None,
    ) -> AIResult: ...


@lru_cache
def model_config() -> dict:
    with (Path(__file__).parent / "ai_models.yaml").open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def estimate_cost(provider: str, model: str, input_tokens: int, output_tokens: int) -> float | None:
    if provider == "ollama":
        return 0.0
    price = (model_config().get(provider) or {}).get(model)
    if not price:
        return None
    return (input_tokens * price["input"] + output_tokens * price["output"]) / 1_000_000


@dataclass
class PurposeConfig:
    provider: str
    model: str | None


def resolve_purpose(session: Session, settings: Settings, purpose: str) -> PurposeConfig:
    """DB overrides (set in Ustawienia) win over env defaults. Secrets stay in env only."""
    row = session.get(AppSetting, f"ai.{purpose}")
    env_provider = settings.ai_provider_draft if purpose == "draft" else settings.ai_provider_offer
    env_model = settings.ai_model_draft if purpose == "draft" else settings.ai_model_offer
    provider = (row.value.get("provider") if row else None) or env_provider
    model = (row.value.get("model") if row else None) or env_model
    if not model and provider in (model_config().get("defaults") or {}):
        model = model_config()["defaults"][provider].get(purpose)
    return PurposeConfig(provider=provider, model=model)


def provider_ready(settings: Settings, provider: str) -> tuple[bool, str]:
    if provider == "none":
        return False, "AI wyłączone"
    if provider == "anthropic" and not settings.anthropic_api_key:
        return False, "Brak ANTHROPIC_API_KEY"
    if provider == "openai" and not settings.openai_api_key:
        return False, "Brak OPENAI_API_KEY"
    if provider == "openrouter" and not settings.openrouter_api_key:
        return False, "Brak OPENROUTER_API_KEY"
    if provider not in (*PROVIDERS, "none"):
        return False, f"Nieznany dostawca: {provider}"
    return True, "OK"


def month_cost(session: Session) -> float:
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return float(
        session.scalar(
            select(func.coalesce(func.sum(AIUsage.est_cost_usd), 0.0)).where(AIUsage.ts >= start)
        )
        or 0.0
    )


def record_usage(
    session: Session, result: AIResult, purpose: str, business_id: str | None
) -> float | None:
    cost = estimate_cost(result.provider, result.model, result.input_tokens, result.output_tokens)
    session.add(
        AIUsage(
            provider=result.provider,
            model=result.model,
            purpose=purpose,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            est_cost_usd=cost or 0.0,
            business_id=business_id,
        )
    )
    return cost
