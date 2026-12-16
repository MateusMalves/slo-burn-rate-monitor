"""Seed a demo service/SLO with a fast-burn hour, then evaluate it.

Usage: alembic upgrade head && python -m scripts.seed
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app import service
from app.db import SessionLocal
from app.schemas import EventIn


def main() -> None:
    now = datetime.now(UTC)
    with SessionLocal() as db:
        svc = service.create_service(db, "checkout-api", "Demo service")
        slo = service.create_slo(
            db,
            svc.id,
            name="availability",
            target_ratio=0.99,
            window_days=30,
            min_events=50,
        )
        events = [
            EventIn(
                event_key=f"seed-{i}",
                occurred_at=now - timedelta(minutes=1),
                good=i >= 200,  # 20% errors: burn rate 20, pages
                source="seed",
            )
            for i in range(1000)
        ]
        print(service.ingest_events(db, slo, events, now=now))
        result = service.evaluate(db, slo, at=now)
        print("opened alerts:", result["opened_alert_ids"])
        for window in result["windows"]:
            print(
                f"{window.window_hours}h burn={window.burn_rate} "
                f"firing={window.firing} severity={window.severity.value}"
            )


if __name__ == "__main__":
    main()
