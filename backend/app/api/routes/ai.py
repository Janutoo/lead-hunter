"""Optional AI drafts and offers, and AI provider settings."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_services
from app.api.routes._common import log_activity
from app.models import (
    Business,
    MessageDraft,
)
from app.services import Services

router = APIRouter()


class AIRequest(BaseModel):
    language: str = Field(default="en", max_length=5)


@router.post("/leads/{lead_id}/ai-draft")
async def ai_draft(
    lead_id: str,
    body: AIRequest,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    from app.ai.base import AIError
    from app.ai.service import PROMPT_VERSION, generate

    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    try:
        result, cost, _ = await generate(db, svc.settings, svc.catalog, b, "draft", body.language)
    except AIError as e:
        db.commit()  # keep usage rows of failed-after-call attempts
        raise HTTPException(502, str(e)) from e
    db.add(
        MessageDraft(
            business_id=b.id,
            language=body.language,
            body=result.text,
            provider=result.provider,
            model=result.model,
            prompt_version=PROMPT_VERSION,
        )
    )
    log_activity(db, b.id, "draft_created", {"provider": result.provider, "model": result.model})
    return {
        "language": body.language,
        "body": result.text,
        "source": "ai",
        "provider": result.provider,
        "model": result.model,
        "note": "Szkic AI – przeczytaj i popraw przed wysłaniem.",
        "cost_usd": cost,
    }


@router.post("/leads/{lead_id}/ai-offer")
async def ai_offer(
    lead_id: str,
    body: AIRequest,
    db: Session = Depends(get_db),
    svc: Services = Depends(get_services),
) -> dict:
    import json as _json

    from app.ai.base import AIError
    from app.ai.service import PROMPT_VERSION, generate

    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    try:
        result, cost, _ = await generate(db, svc.settings, svc.catalog, b, "offer", body.language)
        offer = _json.loads(result.text)
    except AIError as e:
        db.commit()
        raise HTTPException(502, str(e)) from e
    except ValueError as e:
        raise HTTPException(502, "Model zwrócił niepoprawną strukturę oferty") from e
    db.add(
        MessageDraft(
            business_id=b.id,
            kind="offer",
            language=body.language,
            body=result.text,
            provider=result.provider,
            model=result.model,
            prompt_version=PROMPT_VERSION,
        )
    )
    log_activity(db, b.id, "offer_created", {"provider": result.provider, "model": result.model})
    return {"offer": offer, "provider": result.provider, "model": result.model, "cost_usd": cost}


@router.get("/ai/settings")
def ai_settings(db: Session = Depends(get_db), svc: Services = Depends(get_services)) -> dict:
    from app.ai.base import PROVIDERS, PURPOSES, month_cost, provider_ready, resolve_purpose

    out = {}
    for purpose in PURPOSES:
        cfg = resolve_purpose(db, svc.settings, purpose)
        ok, reason = provider_ready(svc.settings, cfg.provider)
        out[purpose] = {
            "provider": cfg.provider,
            "model": cfg.model,
            "ready": ok and bool(cfg.model),
            "reason": reason if ok and cfg.model else (reason if not ok else "Brak modelu"),
        }
    return {
        "purposes": out,
        "providers": [{"key": p, "ready": provider_ready(svc.settings, p)[0]} for p in PROVIDERS],
        "month_cost_usd": round(month_cost(db), 4),
        "monthly_budget_usd": svc.settings.ai_monthly_budget_usd,
    }


class AISettingsIn(BaseModel):
    purpose: Literal["draft", "offer"]
    provider: Literal["anthropic", "openai", "openrouter", "ollama", "none"]
    model: str | None = Field(default=None, max_length=120)


@router.put("/ai/settings")
def set_ai_settings(
    body: AISettingsIn, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    from app.models import AppSetting

    row = db.get(AppSetting, f"ai.{body.purpose}")
    value = {"provider": body.provider, "model": (body.model or "").strip() or None}
    if row is None:
        db.add(AppSetting(key=f"ai.{body.purpose}", value=value))
    else:
        row.value = value
    db.flush()
    return ai_settings(db, svc)
