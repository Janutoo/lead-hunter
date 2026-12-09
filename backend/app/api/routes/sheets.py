"""Google Sheets sync of the filtered lead list."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_services
from app.leads_query import LeadFilters, build_query
from app.services import Services

router = APIRouter()


class SheetsSyncIn(BaseModel):
    spreadsheet_id: str = Field(min_length=10, max_length=200)
    worksheet: str = Field(default="Leady", max_length=100)
    ids: list[str] = Field(default_factory=list, max_length=5_000)
    filters: LeadFilters | None = None


@router.post("/sheets/sync")
async def sheets_sync(
    body: SheetsSyncIn, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> dict:
    import asyncio as _asyncio

    from app.integrations.sheets import SheetsError, sync_to_sheet

    creds = svc.settings.google_sheets_credentials_json
    if not creds:
        raise HTTPException(409, "Google Sheets nie jest skonfigurowane")
    f = (
        LeadFilters(ids=body.ids, view="all", include_chains=True)
        if body.ids
        else (body.filters or LeadFilters(view="best"))
    )
    rows = db.scalars(build_query(f).limit(5000)).all()
    try:
        result = await _asyncio.to_thread(
            sync_to_sheet, creds, body.spreadsheet_id, body.worksheet, rows, svc.catalog
        )
    except SheetsError as e:
        raise HTTPException(502, str(e)) from e
    except Exception as e:  # gspread/google-auth errors
        raise HTTPException(502, f"Błąd Google Sheets: {e}") from e
    return {"rows": len(rows), **result}
