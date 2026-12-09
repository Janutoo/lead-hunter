"""Ingest a recorded real Overpass response twice: no duplicates, manual status preserved."""

import io
import json
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import func, select

from app.exports.columns import COLUMNS
from app.exports.writers import to_csv, to_xlsx
from app.models import Business, BusinessSource, LeadStatus
from app.pipeline.upsert import IngestContext, ingest
from app.providers.overpass import element_to_raw
from app.verification.urls import UrlClassifier

FIXTURE = Path(__file__).parent.parent / "fixtures" / "overpass_sample_restaurants.json"


def _ingest_all(factory, catalog):
    data = json.loads(FIXTURE.read_text())
    ctx = IngestContext(
        catalog.countries["AL"],
        catalog.location("al-ksamil"),
        catalog.industry("restaurants"),
        UrlClassifier(catalog.domains),
    )
    outcomes = []
    with factory() as s:
        for el in data["elements"]:
            raw = element_to_raw(el)
            if raw:
                outcomes.append(ingest(s, raw, ctx).outcome)
        s.commit()
    return outcomes


def test_repeat_ingest_is_idempotent_and_keeps_manual_status(factory, catalog):
    first = _ingest_all(factory, catalog)
    assert first.count("new") > 80  # real named venues in the recorded response
    with factory() as s:
        n1 = s.scalar(select(func.count()).select_from(Business))
        b = s.scalars(select(Business).where(Business.phone_e164.is_not(None))).first()
        b.lead_status = LeadStatus.WARTO_SKONTAKTOWAC
        b.notes = "Właściciel mówi po włosku"
        bid = b.id
        s.commit()
    second = _ingest_all(factory, catalog)
    assert "new" not in second
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Business)) == n1
        assert s.scalar(select(func.count()).select_from(BusinessSource)) == len(
            first
        ) - first.count("suppressed")
        b = s.get(Business, bid)
        assert b.lead_status == LeadStatus.WARTO_SKONTAKTOWAC
        assert b.notes == "Właściciel mówi po włosku"


def test_exports_encoding_and_columns(factory, catalog):
    _ingest_all(factory, catalog)
    with factory() as s:
        rows = s.scalars(select(Business)).all()
        rows[0].name = "Restorant Çardak Sarandë – Łódź żółć"
        csv_bytes = to_csv(rows, catalog)
        xlsx_bytes = to_xlsx(rows, catalog)
    assert csv_bytes.startswith("﻿".encode())
    text = csv_bytes.decode("utf-8-sig")
    assert text.splitlines()[0].split(";")[: len(COLUMNS)] == [c.header for c in COLUMNS]
    assert "Restorant Çardak Sarandë – Łódź żółć" in text
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb["Leady"]
    headers = [c.value for c in ws[1]][: len(COLUMNS)]
    assert headers == [c.header for c in COLUMNS]
    values = [ws.cell(row=r, column=1).value for r in range(2, ws.max_row + 1)]
    assert "Restorant Çardak Sarandë – Łódź żółć" in values
    # Unknown review data is "Brak danych", never 0.
    col = headers.index("Liczba opinii") + 1
    assert {ws.cell(row=r, column=col).value for r in range(2, ws.max_row + 1)} == {"Brak danych"}
    assert "Źródła i licencje" in wb.sheetnames
