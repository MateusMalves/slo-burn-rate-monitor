from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ServiceIn(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,79}$")
    description: str = Field(default="", max_length=500)


class ServiceOut(BaseModel):
    id: int
    name: str
    description: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SloIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    target_ratio: float = Field(gt=0.5, lt=1.0)
    window_days: int = Field(default=30, ge=1, le=90)
    min_events: int = Field(default=100, ge=1, le=1_000_000)


class SloOut(BaseModel):
    id: int
    service_id: int
    name: str
    target_ratio: float
    window_days: int
    min_events: int
    created_at: datetime

    model_config = {"from_attributes": True}


class EventIn(BaseModel):
    event_key: str = Field(min_length=1, max_length=200)
    occurred_at: datetime
    good: bool
    source: str = Field(default="api", max_length=80)


class EventBatchIn(BaseModel):
    events: list[EventIn] = Field(min_length=1, max_length=5000)


class IngestOut(BaseModel):
    accepted: int
    duplicates: int
    rejected: list[dict]


class WindowOut(BaseModel):
    window_hours: int
    threshold: float
    severity: str
    total: int
    bad: int
    error_ratio: float | None
    burn_rate: float | None
    firing: bool
    sufficient_data: bool


class BudgetOut(BaseModel):
    window_days: int
    total: int
    bad: int
    allowed_bad: float
    consumed_ratio: float | None
    remaining_ratio: float | None


class StatusOut(BaseModel):
    slo_id: int
    evaluated_at: datetime
    windows: list[WindowOut]
    error_budget: BudgetOut


class EvaluateIn(BaseModel):
    at: datetime | None = None


class EvaluateOut(StatusOut):
    opened_alert_ids: list[int]
    resolved_alert_ids: list[int]


class AlertActionIn(BaseModel):
    actor: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=500)


class TransitionOut(BaseModel):
    id: int
    from_status: str | None
    to_status: str
    actor: str
    note: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AlertOut(BaseModel):
    id: int
    slo_id: int
    severity: str
    status: str
    burn_rate: float
    window_hours: int
    opened_at: datetime
    acknowledged_at: datetime | None
    acknowledged_by: str | None
    resolved_at: datetime | None
    transitions: list[TransitionOut] = []

    model_config = {"from_attributes": True}
