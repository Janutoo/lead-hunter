"""Message templates, saved drafts and WhatsApp click-to-chat."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.routes._common import log_activity
from app.messages import template_draft
from app.models import (
    Business,
    LeadStatus,
    MessageDraft,
)
from app.phone import whatsapp_link

router = APIRouter()


@router.get("/leads/{lead_id}/template-draft")
def lead_template(lead_id: str, language: str = "en", db: Session = Depends(get_db)) -> dict:
    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    d = template_draft(b, language)
    return {"language": d.language, "body": d.body, "source": d.source, "note": d.note}


class DraftSave(BaseModel):
    language: str
    body: str = Field(min_length=1, max_length=4000)
    provider: str = "template"
    model: str | None = None
    edited: bool = False


@router.post("/leads/{lead_id}/drafts", status_code=201)
def save_draft(lead_id: str, body: DraftSave, db: Session = Depends(get_db)) -> dict:
    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    d = MessageDraft(
        business_id=b.id,
        language=body.language,
        body=body.body,
        provider=body.provider,
        model=body.model,
        edited=body.edited,
    )
    db.add(d)
    log_activity(db, b.id, "draft_saved", {"language": body.language, "provider": body.provider})
    if b.lead_status in (LeadStatus.NOWY, LeadStatus.DO_SPRAWDZENIA, LeadStatus.WARTO_SKONTAKTOWAC):
        log_activity(
            db,
            b.id,
            "status_change",
            {"from": b.lead_status, "to": LeadStatus.WIADOMOSC_PRZYGOTOWANA},
        )
        b.lead_status = LeadStatus.WIADOMOSC_PRZYGOTOWANA
        b.status_changed_at = datetime.now(UTC)
    db.flush()
    return {"id": d.id}


class WhatsAppOpen(BaseModel):
    message: str | None = Field(default=None, max_length=4000)


@router.post("/leads/{lead_id}/whatsapp")
def whatsapp_open(lead_id: str, body: WhatsAppOpen, db: Session = Depends(get_db)) -> dict:
    """Builds the wa.me link and logs that it was OPENED. This is not proof a message was sent."""
    b = db.get(Business, lead_id)
    if b is None:
        raise HTTPException(404, "Nie znaleziono firmy")
    if b.lead_status == LeadStatus.NIE_KONTAKTOWAC:
        raise HTTPException(409, "Firma oznaczona jako NIE KONTAKTOWAĆ")
    if not b.phone_e164:
        raise HTTPException(409, "Brak poprawnego numeru telefonu")
    log_activity(db, b.id, "whatsapp_link_opened", {"note": "otwarcie linku ≠ wysłanie wiadomości"})
    return {"url": whatsapp_link(b.phone_e164, body.message)}
