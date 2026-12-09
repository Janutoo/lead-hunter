"""CSV (UTF-8 with BOM for Excel) and XLSX writers."""

import csv
import io
from datetime import UTC, datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.catalog.loader import Catalog
from app.exports.columns import all_columns, headers, row_values
from app.i18n import tr
from app.models import Business

_BAND_FILL = {
    "very_high": "CDEBDC",
    "high": "EAF7F0",
    "medium": "F4F5F6",
}


def to_csv(
    businesses: list[Business], catalog: Catalog, delimiter: str = ";", extended: bool = True
) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimiter, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    w.writerow(headers(extended))
    for b in businesses:
        w.writerow(row_values(b, catalog, extended))
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(
    businesses: list[Business], catalog: Catalog, extended: bool = True, title: str = "Leady"
) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = tr(title)[:31]
    cols = all_columns(extended)
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="0C5C41")
    for i, (col, header) in enumerate(zip(cols, headers(extended), strict=True), start=1):
        cell = ws.cell(row=1, column=i, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = col.width
    score_idx = next(i for i, c in enumerate(cols, start=1) if c.header == "Potencjał")
    for r, b in enumerate(businesses, start=2):
        for i, (col, value) in enumerate(
            zip(cols, row_values(b, catalog, extended), strict=True), start=1
        ):
            cell = ws.cell(row=r, column=i, value=value)
            if col.link and isinstance(value, str) and value.startswith("http"):
                cell.hyperlink = value
                cell.font = Font(color="0C5C41", underline="single")
        fill = _BAND_FILL.get(b.lead_score_band or "")
        if fill:
            ws.cell(row=r, column=score_idx).fill = PatternFill("solid", fgColor=fill)
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{max(1, len(businesses) + 1)}"
    ws.row_dimensions[1].height = 30

    info = wb.create_sheet(tr("Źródła i licencje"))
    lines = [
        ("Lead Hunter – eksport", f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC"),
        ("Liczba rekordów", len(businesses)),
        ("OpenStreetMap", "© OpenStreetMap contributors, ODbL 1.0 – openstreetmap.org/copyright"),
        (
            "Overture Maps",
            "Overture Maps Foundation, CDLA-Permissive-2.0 / Apache-2.0 "
            "(licencja zależna od źródła) – docs.overturemaps.org/attribution",
        ),
        ("Google / Brave", "Dane z Google Places i Brave nie są eksportowane (warunki API)."),
        ("Opinie i oceny", "Brak danych – aktywne źródła nie udostępniają opinii do zapisu."),
        ("Status strony", "„Nie odnaleziono strony” nie oznacza, że firma na pewno jej nie ma."),
        ("Kontakt", "Publiczny numer nie oznacza zgody na marketing ani aktywnego WhatsApp."),
    ]
    for r, (k, v) in enumerate(lines, start=1):
        info.cell(row=r, column=1, value=tr(k)).font = Font(bold=True)
        info.cell(row=r, column=2, value=tr(v) if isinstance(v, str) else v)
    info.column_dimensions["A"].width = 32
    info.column_dimensions["B"].width = 110
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
