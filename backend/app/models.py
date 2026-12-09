"""SQLAlchemy models.

Provenance rule: provider data lives in BusinessSource rows; the Business row is a merged view
rebuilt from its sources plus fields the user owns (lead_status, notes), which re-scans never touch.
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def now_utc() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid.uuid4())


class WebsiteStatus(StrEnum):
    WEBSITE_FOUND = "WEBSITE_FOUND"
    NO_WEBSITE_DISCOVERED = "NO_WEBSITE_DISCOVERED"
    SOCIAL_MEDIA_ONLY = "SOCIAL_MEDIA_ONLY"
    DIRECTORY_ONLY = "DIRECTORY_ONLY"
    WEBSITE_NEEDS_REVIEW = "WEBSITE_NEEDS_REVIEW"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    NOT_CHECKED = "NOT_CHECKED"


class EvidenceLevel(StrEnum):
    NONE = "none"
    SOURCES = "sources"
    PROBE = "probe"
    SEARCH = "search"
    MANUAL = "manual"


class LeadStatus(StrEnum):
    NOWY = "NOWY"
    DO_SPRAWDZENIA = "DO_SPRAWDZENIA"
    WARTO_SKONTAKTOWAC = "WARTO_SKONTAKTOWAC"
    WIADOMOSC_PRZYGOTOWANA = "WIADOMOSC_PRZYGOTOWANA"
    SKONTAKTOWANO = "SKONTAKTOWANO"
    ODPOWIEDZIAL = "ODPOWIEDZIAL"
    ZAINTERESOWANY = "ZAINTERESOWANY"
    NIEZAINTERESOWANY = "NIEZAINTERESOWANY"
    KLIENT = "KLIENT"
    NIE_KONTAKTOWAC = "NIE_KONTAKTOWAC"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


def _ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now_utc)


class Business(Base):
    __tablename__ = "businesses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(300))
    name_normalized: Mapped[str] = mapped_column(String(300), index=True)
    category_key: Mapped[str | None] = mapped_column(String(60), index=True)
    industry_keys: Mapped[list] = mapped_column(JSON, default=list)
    categories: Mapped[list] = mapped_column(JSON, default=list)
    country_code: Mapped[str] = mapped_column(String(2), index=True)
    region: Mapped[str | None] = mapped_column(String(120))
    city: Mapped[str | None] = mapped_column(String(120), index=True)
    location_key: Mapped[str | None] = mapped_column(String(60), index=True)
    address: Mapped[str | None] = mapped_column(String(400))
    postcode: Mapped[str | None] = mapped_column(String(20))
    lat: Mapped[float | None] = mapped_column(Float, index=True)
    lon: Mapped[float | None] = mapped_column(Float, index=True)

    phone_e164: Mapped[str | None] = mapped_column(String(20), index=True)
    phones: Mapped[list] = mapped_column(JSON, default=list)
    website_url: Mapped[str | None] = mapped_column(String(500))
    website_domain: Mapped[str | None] = mapped_column(String(255), index=True)
    urls: Mapped[list] = mapped_column(JSON, default=list)
    socials: Mapped[dict] = mapped_column(JSON, default=dict)
    opening_hours: Mapped[str | None] = mapped_column(String(300))
    brand: Mapped[str | None] = mapped_column(String(200))
    is_chain: Mapped[bool] = mapped_column(Boolean, default=False)
    source_url: Mapped[str | None] = mapped_column(String(500))
    maps_url: Mapped[str | None] = mapped_column(String(600))
    providers: Mapped[list] = mapped_column(JSON, default=list)
    overture_confidence: Mapped[float | None] = mapped_column(Float)
    operating_status: Mapped[str | None] = mapped_column(String(40))
    field_sources: Mapped[dict] = mapped_column(JSON, default=dict)

    google_place_id: Mapped[str | None] = mapped_column(String(200))
    google_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    website_status: Mapped[str] = mapped_column(
        String(40), default=WebsiteStatus.NOT_CHECKED, index=True
    )
    website_found_confidence: Mapped[float | None] = mapped_column(Float)
    absence_evidence_level: Mapped[str | None] = mapped_column(String(20))
    website_free_builder: Mapped[bool] = mapped_column(Boolean, default=False)
    website_evidence: Mapped[list] = mapped_column(JSON, default=list)
    website_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Structured review reason (likely, likely_hint, likely_blocked, dead, maintenance, unchecked,
    # blocked_domain) and quality signals of a found site – both from OUR own checks.
    website_reason: Mapped[str | None] = mapped_column(String(30))
    website_quality: Mapped[dict | None] = mapped_column(JSON)
    opportunity_type: Mapped[str | None] = mapped_column(String(20))
    # Display state (app.verification.state.website_state), stored for filtering; set by rescore.
    website_state: Mapped[str | None] = mapped_column(String(20), index=True)

    # Manual verification: the user's own decision. Never overwritten by automated rescans.
    # A verdict made from Google Maps stores no Google URL (manual_url stays empty).
    manual_verdict: Mapped[str | None] = mapped_column(String(20))  # has_site|no_site|social_only
    manual_url: Mapped[str | None] = mapped_column(String(500))
    manual_source: Mapped[str | None] = mapped_column(String(30))
    manual_note: Mapped[str | None] = mapped_column(Text)
    manual_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_domains: Mapped[list | None] = mapped_column(JSON)

    lead_score: Mapped[int | None] = mapped_column(Integer, index=True)
    lead_score_band: Mapped[str | None] = mapped_column(String(20))
    lead_score_breakdown: Mapped[list] = mapped_column(JSON, default=list)
    lead_score_explanation: Mapped[str | None] = mapped_column(Text)

    lead_status: Mapped[str] = mapped_column(String(40), default=LeadStatus.NOWY, index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    first_seen_at: Mapped[datetime] = _ts()
    last_seen_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )
    merged_into_id: Mapped[str | None] = mapped_column(String(36))

    sources: Mapped[list["BusinessSource"]] = relationship(
        back_populates="business", cascade="all, delete-orphan"
    )


Index("ix_businesses_geo", Business.lat, Business.lon)


class BusinessSource(Base):
    __tablename__ = "business_sources"
    __table_args__ = (UniqueConstraint("provider", "provider_id", name="uq_source_provider_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(30))
    provider_id: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(300))
    data: Mapped[dict] = mapped_column(JSON)
    license: Mapped[str | None] = mapped_column(String(120))
    first_seen_at: Mapped[datetime] = _ts()
    fetched_at: Mapped[datetime] = _ts()

    business: Mapped[Business] = relationship(back_populates="sources")


class BusinessKey(Base):
    """Lookup keys for deduplication (phone, website domain, social profile)."""

    __tablename__ = "business_keys"
    __table_args__ = (
        UniqueConstraint("business_id", "kind", "value", name="uq_business_key"),
        Index("ix_business_keys_kind_value", "kind", "value"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))
    value: Mapped[str] = mapped_column(String(300))


class DuplicateCandidate(Base):
    __tablename__ = "duplicate_candidates"
    __table_args__ = (UniqueConstraint("a_id", "b_id", name="uq_dup_pair"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    a_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    b_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    score: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = _ts()


class SuppressedSource(Base):
    """Tombstones: provider records the user deleted or marked NIE KONTAKTOWAĆ + deleted."""

    __tablename__ = "suppressed_sources"
    __table_args__ = (UniqueConstraint("provider", "provider_id", name="uq_suppressed"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(30))
    provider_id: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = _ts()


class DiscoveryJob(Base):
    __tablename__ = "discovery_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(20), default="manual")
    params: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default=JobStatus.QUEUED, index=True)
    phase: Mapped[str | None] = mapped_column(String(40))
    counters: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    current_provider: Mapped[str | None] = mapped_column(String(30))
    current_location: Mapped[str | None] = mapped_column(String(120))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    schedule_id: Mapped[int | None] = mapped_column(Integer)
    parent_job_id: Mapped[str | None] = mapped_column(String(36))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobUnit(Base):
    """One (location × industry × provider) unit of work. Proves what was actually processed."""

    __tablename__ = "job_units"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("discovery_jobs.id", ondelete="CASCADE"), index=True
    )
    location_key: Mapped[str] = mapped_column(String(60))
    industry_key: Mapped[str] = mapped_column(String(60))
    provider: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    found: Mapped[int] = mapped_column(Integer, default=0)
    new: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobEvent(Base):
    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("discovery_jobs.id", ondelete="CASCADE"), index=True
    )
    ts: Mapped[datetime] = _ts()
    level: Mapped[str] = mapped_column(String(10), default="info")
    message: Mapped[str] = mapped_column(Text)


class JobBusiness(Base):
    __tablename__ = "job_businesses"
    __table_args__ = (UniqueConstraint("job_id", "business_id", name="uq_job_business"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("discovery_jobs.id", ondelete="CASCADE"), index=True
    )
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    is_new: Mapped[bool] = mapped_column(Boolean, default=False)


class LocationCoverage(Base):
    __tablename__ = "location_coverage"
    __table_args__ = (
        UniqueConstraint("location_key", "industry_key", "provider", name="uq_coverage"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_key: Mapped[str] = mapped_column(String(60))
    industry_key: Mapped[str] = mapped_column(String(60))
    provider: Mapped[str] = mapped_column(String(30))
    last_completed_at: Mapped[datetime] = _ts()
    results: Mapped[int] = mapped_column(Integer, default=0)


class OvertureExtract(Base):
    __tablename__ = "overture_extracts"
    __table_args__ = (UniqueConstraint("location_key", name="uq_overture_location"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_key: Mapped[str] = mapped_column(String(60))
    release: Mapped[str] = mapped_column(String(40))
    radius_m: Mapped[int] = mapped_column(Integer)
    path: Mapped[str] = mapped_column(String(500))
    rows: Mapped[int] = mapped_column(Integer)
    synced_at: Mapped[datetime] = _ts()


class WebsiteCheck(Base):
    __tablename__ = "website_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    method: Mapped[str] = mapped_column(String(30))
    url: Mapped[str | None] = mapped_column(String(600))
    http_status: Mapped[int | None] = mapped_column(Integer)
    final_url: Mapped[str | None] = mapped_column(String(600))
    outcome: Mapped[str] = mapped_column(String(30))
    signals: Mapped[dict] = mapped_column(JSON, default=dict)
    checked_at: Mapped[datetime] = _ts()


class VerificationAttempt(Base):
    """Records that a paid/restricted check ran (never its API output)."""

    __tablename__ = "verification_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    method: Mapped[str] = mapped_column(String(30))
    outcome_status: Mapped[str | None] = mapped_column(String(40))
    attempted_at: Mapped[datetime] = _ts()


class MessageDraft(Base):
    __tablename__ = "message_drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20), default="whatsapp")
    language: Mapped[str] = mapped_column(String(5))
    body: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(20))
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )


class LeadActivity(Base):
    __tablename__ = "lead_activities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    ts: Mapped[datetime] = _ts()


class Schedule(Base):
    __tablename__ = "schedules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200))
    cron: Mapped[str] = mapped_column(String(100))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    job_kind: Mapped[str] = mapped_column(String(20), default="smart")
    job_params: Mapped[dict] = mapped_column(JSON)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_job_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = _ts()


class ProviderUsage(Base):
    __tablename__ = "provider_usage"
    __table_args__ = (UniqueConstraint("provider", "period", name="uq_usage_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(30))
    period: Mapped[str] = mapped_column(String(12))  # "d:2026-10-16" or "m:2026-10"
    calls: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)


class AIUsage(Base):
    __tablename__ = "ai_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(100))
    purpose: Mapped[str] = mapped_column(String(20))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    est_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    business_id: Mapped[str | None] = mapped_column(String(36))
    ts: Mapped[datetime] = _ts()


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )
