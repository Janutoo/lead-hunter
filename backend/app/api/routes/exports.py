"""CSV / XLSX export of the filtered lead list."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_services
from app.api.routes._common import log_activity
from app.exports.writers import to_csv, to_xlsx
from app.leads_query import LeadFilters, build_query
from app.services import Services

router = APIRouter()


class ExportIn(BaseModel):
    format: Literal["xlsx", "csv"] = "xlsx"
    ids: list[str] = Field(default_factory=list, max_length=20_000)
    filters: LeadFilters | None = None
    sort: str = "score"
    csv_delimiter: Literal[";", ","] = ";"


@router.post("/exports")
def export(
    body: ExportIn, db: Session = Depends(get_db), svc: Services = Depends(get_services)
) -> Response:
    f = body.filters or LeadFilters(view="all")
    if body.ids:
        f = LeadFilters(ids=body.ids, view="all", include_chains=True)
    rows = db.scalars(build_query(f, body.sort, "desc").limit(20_000)).all()
    for b in rows:
        log_activity(db, b.id, "exported", {"format": body.format})
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    if body.format == "csv":
        data = to_csv(rows, svc.catalog, delimiter=body.csv_delimiter)
        media, ext = "text/csv; charset=utf-8", "csv"
    else:
        data = to_xlsx(rows, svc.catalog)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ext = "xlsx"
    return Response(
        content=data,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="leady-{stamp}.{ext}"',
            "X-Export-Count": str(len(rows)),
        },
    )
