"""Helpers shared by several route modules."""

from sqlalchemy.orm import Session

from app.models import LeadActivity
from app.services import Services


def log_activity(db: Session, business_id: str, type_: str, payload: dict | None = None) -> None:
    db.add(LeadActivity(business_id=business_id, type=type_, payload=payload or {}))


def ai_ready(svc: Services) -> bool:
    from app.ai.base import provider_ready, resolve_purpose

    with svc.factory() as s:
        cfg = resolve_purpose(s, svc.settings, "draft")
    return provider_ready(svc.settings, cfg.provider)[0] and bool(cfg.model)
