"""Per-provider usage counters and budgets (daily/monthly) stored in the database."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db import session_scope
from app.models import ProviderUsage


def _periods(now: datetime | None = None) -> tuple[str, str]:
    now = now or datetime.now(UTC)
    return f"d:{now:%Y-%m-%d}", f"m:{now:%Y-%m}"


class UsageTracker:
    def __init__(self, factory: sessionmaker[Session]):
        self.factory = factory

    def _get(self, session: Session, provider: str, period: str) -> ProviderUsage:
        row = session.scalar(
            select(ProviderUsage).where(
                ProviderUsage.provider == provider, ProviderUsage.period == period
            )
        )
        if row is None:
            row = ProviderUsage(provider=provider, period=period, calls=0, errors=0)
            session.add(row)
            session.flush()
        return row

    def counts(self, provider: str) -> dict[str, int]:
        day, month = _periods()
        with session_scope(self.factory) as s:
            d = self._get(s, provider, day)
            m = self._get(s, provider, month)
            return {"day": d.calls, "month": m.calls, "day_errors": d.errors}

    def within_budget(
        self, provider: str, daily: int | None = None, monthly: int | None = None
    ) -> bool:
        c = self.counts(provider)
        if daily is not None and c["day"] >= daily:
            return False
        return not (monthly is not None and c["month"] >= monthly)

    def record(self, provider: str, *, error: bool = False) -> None:
        with session_scope(self.factory) as s:
            for period in _periods():
                row = self._get(s, provider, period)
                row.calls += 1
                if error:
                    row.errors += 1
