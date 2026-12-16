from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.burn import ALERT_WINDOWS, WindowResult, error_budget, evaluate_window
from app.models import (
    Alert,
    AlertStatus,
    AlertTransition,
    Service,
    Severity,
    SliEvent,
    Slo,
)
from app.schemas import EventIn

MAX_FUTURE_SKEW = timedelta(minutes=5)
MAX_EVENT_AGE = timedelta(days=90)


class ConflictError(Exception):
    pass


class NotFoundError(Exception):
    pass


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def create_service(db: Session, name: str, description: str) -> Service:
    if db.scalar(select(Service).where(Service.name == name)):
        raise ConflictError(f"service '{name}' already exists")
    svc = Service(name=name, description=description)
    db.add(svc)
    db.commit()
    db.refresh(svc)
    return svc


def create_slo(db: Session, service_id: int, **fields) -> Slo:
    if not db.get(Service, service_id):
        raise NotFoundError("service not found")
    dup = db.scalar(
        select(Slo).where(Slo.service_id == service_id, Slo.name == fields["name"])
    )
    if dup:
        raise ConflictError("an SLO with this name already exists for the service")
    slo = Slo(service_id=service_id, **fields)
    db.add(slo)
    db.commit()
    db.refresh(slo)
    return slo


def get_slo(db: Session, slo_id: int) -> Slo:
    slo = db.get(Slo, slo_id)
    if not slo:
        raise NotFoundError("slo not found")
    return slo


def ingest_events(
    db: Session, slo: Slo, events: list[EventIn], now: datetime | None = None
) -> dict:
    """Idempotent batch ingest: known event_keys are counted, not re-inserted."""
    now = _aware(now or datetime.now(UTC))
    keys = [e.event_key for e in events]
    existing = set(
        db.scalars(
            select(SliEvent.event_key).where(
                SliEvent.slo_id == slo.id, SliEvent.event_key.in_(keys)
            )
        )
    )
    accepted = duplicates = 0
    rejected: list[dict] = []
    seen_in_batch: set[str] = set()
    for event in events:
        occurred = _aware(event.occurred_at)
        if event.event_key in existing or event.event_key in seen_in_batch:
            duplicates += 1
            continue
        if occurred > now + MAX_FUTURE_SKEW:
            rejected.append(
                {"event_key": event.event_key, "reason": "occurred_at in future"}
            )
            continue
        if occurred < now - MAX_EVENT_AGE:
            rejected.append(
                {"event_key": event.event_key, "reason": "occurred_at too old"}
            )
            continue
        seen_in_batch.add(event.event_key)
        db.add(
            SliEvent(
                slo_id=slo.id,
                event_key=event.event_key,
                occurred_at=occurred,
                good=event.good,
                source=event.source,
            )
        )
        accepted += 1
    db.commit()
    return {"accepted": accepted, "duplicates": duplicates, "rejected": rejected}


def _counts(
    db: Session, slo_id: int, start: datetime, end: datetime
) -> tuple[int, int]:
    total, bad = db.execute(
        select(
            func.count(SliEvent.id),
            func.coalesce(func.sum(case((SliEvent.good.is_(False), 1), else_=0)), 0),
        ).where(
            SliEvent.slo_id == slo_id,
            SliEvent.occurred_at >= start,
            SliEvent.occurred_at <= end,
        )
    ).one()
    return int(total), int(bad)


def slo_status(db: Session, slo: Slo, at: datetime | None = None) -> dict:
    at = _aware(at or datetime.now(UTC))
    windows: list[WindowResult] = []
    for hours, threshold, severity in ALERT_WINDOWS:
        total, bad = _counts(db, slo.id, at - timedelta(hours=hours), at)
        windows.append(
            evaluate_window(
                hours, threshold, severity, total, bad, slo.target_ratio, slo.min_events
            )
        )
    total, bad = _counts(db, slo.id, at - timedelta(days=slo.window_days), at)
    return {
        "slo_id": slo.id,
        "evaluated_at": at,
        "windows": windows,
        "error_budget": error_budget(total, bad, slo.target_ratio, slo.window_days),
    }


def _transition(
    db: Session, alert: Alert, to: AlertStatus, actor: str, note: str
) -> None:
    db.add(
        AlertTransition(
            alert_id=alert.id,
            from_status=alert.status.value if alert.status else None,
            to_status=to.value,
            actor=actor,
            note=note,
        )
    )
    alert.status = to


def evaluate(db: Session, slo: Slo, at: datetime | None = None) -> dict:
    """Open alerts for firing severities; auto-resolve ones that stopped firing.

    One open alert per (slo, severity): re-evaluating while it fires updates
    the observed burn rate instead of paging twice for the same incident.
    """
    status = slo_status(db, slo, at)
    at = status["evaluated_at"]
    opened: list[int] = []
    resolved: list[int] = []
    for severity in Severity:
        firing = [w for w in status["windows"] if w.severity is severity and w.firing]
        open_alert = db.scalar(
            select(Alert).where(
                Alert.slo_id == slo.id,
                Alert.severity == severity,
                Alert.status != AlertStatus.RESOLVED,
            )
        )
        if firing:
            worst = max(firing, key=lambda w: w.burn_rate or 0)
            if open_alert:
                open_alert.burn_rate = worst.burn_rate
                open_alert.window_hours = worst.window_hours
            else:
                alert = Alert(
                    slo_id=slo.id,
                    severity=severity,
                    burn_rate=worst.burn_rate,
                    window_hours=worst.window_hours,
                    opened_at=at,
                )
                db.add(alert)
                db.flush()
                db.add(
                    AlertTransition(
                        alert_id=alert.id,
                        from_status=None,
                        to_status=AlertStatus.FIRING.value,
                        actor="system",
                        note=f"burn {worst.burn_rate:.2f} over {worst.window_hours}h "
                        f"(threshold {worst.threshold})",
                    )
                )
                opened.append(alert.id)
        elif open_alert and open_alert.status is AlertStatus.FIRING:
            # Acknowledged alerts stay open until a human resolves them.
            _transition(
                db, open_alert, AlertStatus.RESOLVED, "system", "burn rate recovered"
            )
            open_alert.resolved_at = at
            resolved.append(open_alert.id)
    db.commit()
    return {**status, "opened_alert_ids": opened, "resolved_alert_ids": resolved}


def act_on_alert(
    db: Session, alert_id: int, action: str, actor: str, note: str
) -> Alert:
    alert = db.get(Alert, alert_id)
    if not alert:
        raise NotFoundError("alert not found")
    now = datetime.now(UTC)
    if action == "ack":
        if alert.status is not AlertStatus.FIRING:
            raise ConflictError(f"cannot ack an alert in status {alert.status.value}")
        _transition(db, alert, AlertStatus.ACKNOWLEDGED, actor, note)
        alert.acknowledged_at = now
        alert.acknowledged_by = actor
    elif action == "resolve":
        if alert.status is AlertStatus.RESOLVED:
            raise ConflictError("alert is already resolved")
        _transition(db, alert, AlertStatus.RESOLVED, actor, note)
        alert.resolved_at = now
    else:  # pragma: no cover - guarded by the API layer
        raise ValueError(action)
    db.commit()
    db.refresh(alert)
    return alert
