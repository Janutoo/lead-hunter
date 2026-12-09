"""Optional Google Sheets sync (service account). Upserts rows by the 'ID leada' column.

Only storable data is synced (same columns as the Excel export) – never Google/Brave content.
"""

import json
from pathlib import Path

from app.catalog.loader import Catalog
from app.exports.columns import all_columns, headers, row_values
from app.i18n import tr
from app.models import Business

ID_HEADER = "ID leada"


class SheetsError(Exception):
    pass


def _client(credentials: str):
    try:
        import gspread
    except ImportError as e:  # pragma: no cover - dependency is installed in the project
        raise SheetsError("Brak biblioteki gspread") from e
    try:
        info = (
            json.loads(credentials)
            if credentials.strip().startswith("{")
            else json.loads(Path(credentials).read_text(encoding="utf-8"))
        )
    except (OSError, ValueError) as e:
        raise SheetsError(
            "Niepoprawne GOOGLE_SHEETS_CREDENTIALS_JSON (JSON lub ścieżka do pliku)"
        ) from e
    return gspread.service_account_from_dict(info)


def sync_rows(worksheet, businesses: list[Business], catalog: Catalog) -> dict:
    """Pure-ish upsert against a gspread-like worksheet (get_all_values/update/append_rows)."""
    header_row = headers(extended=True)
    values = worksheet.get_all_values()
    if not values:
        worksheet.update([header_row], "A1")
        values = [header_row]
    if values[0] != header_row:
        raise SheetsError("Arkusz ma inne kolumny niż eksport Lead Hunter – użyj pustej zakładki")
    id_col = header_row.index(tr(ID_HEADER))
    # Sheet row number (1-based; row 1 is the header) for every lead already in the sheet.
    row_of = {row[id_col]: i + 1 for i, row in enumerate(values[1:], start=1) if len(row) > id_col}
    updated = appended = 0
    new_rows = []
    for b in businesses:
        row = [("" if v is None else v) for v in row_values(b, catalog, extended=True)]
        if b.id in row_of:
            worksheet.update([row], f"A{row_of[b.id]}")
            updated += 1
        else:
            new_rows.append(row)
    if new_rows:
        worksheet.append_rows(new_rows, value_input_option="RAW")
        appended = len(new_rows)
    return {"updated": updated, "appended": appended}


def sync_to_sheet(
    credentials: str,
    spreadsheet_id: str,
    worksheet_name: str,
    businesses: list[Business],
    catalog: Catalog,
) -> dict:
    import gspread

    gc = _client(credentials)
    try:
        sh = gc.open_by_key(spreadsheet_id)
    except gspread.SpreadsheetNotFound as e:
        raise SheetsError(
            "Nie znaleziono arkusza – udostępnij go adresowi konta serwisowego"
        ) from e
    try:
        ws = sh.worksheet(worksheet_name)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=worksheet_name, rows=1000, cols=len(all_columns(True)))
    return sync_rows(ws, businesses, catalog)
