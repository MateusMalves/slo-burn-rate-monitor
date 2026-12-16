from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import service
from app.config import settings
from app.db import get_db
from app.models import Alert, AlertStatus, Service, Severity, Slo
from app.schemas import (
    AlertActionIn,
    AlertOut,
    EvaluateIn,
    EvaluateOut,
    EventBatchIn,
    IngestOut,
    ServiceIn,
    ServiceOut,
    SloIn,
    SloOut,
    StatusOut,
)

router = APIRouter()


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    # Writes are open only when no API_KEY is configured (local demo mode).
    if settings.api_key and x_api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="invalid or missing API key")


def _raise(exc: Exception) -> None:
    if isinstance(exc, service.NotFoundError):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.post(
    "/services",
    response_model=ServiceOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def create_service(payload: ServiceIn, db: Session = Depends(get_db)):
    try:
        return service.create_service(db, payload.name, payload.description)
    except service.ConflictError as exc:
        _raise(exc)


@router.get("/services", response_model=list[ServiceOut])
def list_services(db: Session = Depends(get_db)):
    return db.scalars(select(Service).order_by(Service.name)).all()


@router.post(
    "/services/{service_id}/slos",
    response_model=SloOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def create_slo(service_id: int, payload: SloIn, db: Session = Depends(get_db)):
    try:
        return service.create_slo(db, service_id, **payload.model_dump())
    except (service.NotFoundError, service.ConflictError) as exc:
        _raise(exc)


@router.get("/services/{service_id}/slos", response_model=list[SloOut])
def list_slos(service_id: int, db: Session = Depends(get_db)):
    if not db.get(Service, service_id):
        raise HTTPException(status_code=404, detail="service not found")
    return db.scalars(
        select(Slo).where(Slo.service_id == service_id).order_by(Slo.name)
    ).all()


@router.post(
    "/slos/{slo_id}/events:batch",
    response_model=IngestOut,
    dependencies=[Depends(require_api_key)],
)
def ingest(slo_id: int, payload: EventBatchIn, db: Session = Depends(get_db)):
    try:
        slo = service.get_slo(db, slo_id)
    except service.NotFoundError as exc:
        _raise(exc)
    return service.ingest_events(db, slo, payload.events)


@router.get("/slos/{slo_id}/status", response_model=StatusOut)
def status(
    slo_id: int,
    at: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
):
    try:
        slo = service.get_slo(db, slo_id)
    except service.NotFoundError as exc:
        _raise(exc)
    return service.slo_status(db, slo, at)


@router.post(
    "/slos/{slo_id}/evaluate",
    response_model=EvaluateOut,
    dependencies=[Depends(require_api_key)],
)
def evaluate(slo_id: int, payload: EvaluateIn, db: Session = Depends(get_db)):
    try:
        slo = service.get_slo(db, slo_id)
    except service.NotFoundError as exc:
        _raise(exc)
    return service.evaluate(db, slo, payload.at)


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(
    status: AlertStatus | None = None,
    severity: Severity | None = None,
    db: Session = Depends(get_db),
):
    query = select(Alert).order_by(Alert.opened_at.desc())
    if status:
        query = query.where(Alert.status == status)
    if severity:
        query = query.where(Alert.severity == severity)
    return db.scalars(query).all()


@router.get("/alerts/{alert_id}", response_model=AlertOut)
def get_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.get(Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="alert not found")
    return alert


@router.post(
    "/alerts/{alert_id}/ack",
    response_model=AlertOut,
    dependencies=[Depends(require_api_key)],
)
def ack(alert_id: int, payload: AlertActionIn, db: Session = Depends(get_db)):
    try:
        return service.act_on_alert(db, alert_id, "ack", payload.actor, payload.note)
    except (service.NotFoundError, service.ConflictError) as exc:
        _raise(exc)


@router.post(
    "/alerts/{alert_id}/resolve",
    response_model=AlertOut,
    dependencies=[Depends(require_api_key)],
)
def resolve(alert_id: int, payload: AlertActionIn, db: Session = Depends(get_db)):
    try:
        return service.act_on_alert(
            db, alert_id, "resolve", payload.actor, payload.note
        )
    except (service.NotFoundError, service.ConflictError) as exc:
        _raise(exc)
