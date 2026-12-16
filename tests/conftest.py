from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.db import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def slo_id(client):
    svc = client.post("/services", json={"name": "checkout-api"}).json()
    slo = client.post(
        f"/services/{svc['id']}/slos",
        json={"name": "availability", "target_ratio": 0.99, "min_events": 50},
    ).json()
    return slo["id"]


def make_events(
    total: int, bad: int, at: datetime = NOW, prefix: str = "e"
) -> list[dict]:
    return [
        {
            "event_key": f"{prefix}-{i}",
            "occurred_at": (at - timedelta(minutes=1)).isoformat(),
            "good": i >= bad,
        }
        for i in range(total)
    ]
