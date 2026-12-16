from __future__ import annotations

import enum
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Severity(enum.StrEnum):
    PAGE = "page"
    TICKET = "ticket"


class AlertStatus(enum.StrEnum):
    FIRING = "firing"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class Service(Base):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    description: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    slos: Mapped[list[Slo]] = relationship(back_populates="service")


class Slo(Base):
    __tablename__ = "slos"
    __table_args__ = (
        UniqueConstraint("service_id", "name", name="uq_slo_service_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(
        ForeignKey("services.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(120))
    target_ratio: Mapped[float] = mapped_column(Float)  # e.g. 0.999
    window_days: Mapped[int] = mapped_column(Integer, default=30)
    min_events: Mapped[int] = mapped_column(Integer, default=100)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    service: Mapped[Service] = relationship(back_populates="slos")
    events: Mapped[list[SliEvent]] = relationship(back_populates="slo")
    alerts: Mapped[list[Alert]] = relationship(back_populates="slo")


class SliEvent(Base):
    """One observed request/outcome. `event_key` makes ingestion idempotent."""

    __tablename__ = "sli_events"
    __table_args__ = (
        UniqueConstraint("slo_id", "event_key", name="uq_event_slo_key"),
        Index("ix_event_slo_time", "slo_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slo_id: Mapped[int] = mapped_column(ForeignKey("slos.id", ondelete="CASCADE"))
    event_key: Mapped[str] = mapped_column(String(200))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    good: Mapped[bool] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(80), default="api")

    slo: Mapped[Slo] = relationship(back_populates="events")


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (Index("ix_alert_slo_status", "slo_id", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    slo_id: Mapped[int] = mapped_column(ForeignKey("slos.id", ondelete="CASCADE"))
    severity: Mapped[Severity] = mapped_column(Enum(Severity, native_enum=False))
    status: Mapped[AlertStatus] = mapped_column(
        Enum(AlertStatus, native_enum=False), default=AlertStatus.FIRING
    )
    burn_rate: Mapped[float] = mapped_column(Float)
    window_hours: Mapped[int] = mapped_column(Integer)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_by: Mapped[str | None] = mapped_column(String(120))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    slo: Mapped[Slo] = relationship(back_populates="alerts")
    transitions: Mapped[list[AlertTransition]] = relationship(
        back_populates="alert", order_by="AlertTransition.id"
    )


class AlertTransition(Base):
    __tablename__ = "alert_transitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"))
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30))
    actor: Mapped[str] = mapped_column(String(120), default="system")
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    alert: Mapped[Alert] = relationship(back_populates="transitions")
