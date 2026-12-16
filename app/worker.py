"""Periodic evaluator: `python -m app.worker --interval 60`."""

from __future__ import annotations

import argparse
import time

from sqlalchemy import select

from app import service
from app.db import SessionLocal
from app.models import Slo


def run_once() -> None:
    with SessionLocal() as db:
        for slo in db.scalars(select(Slo)).all():
            result = service.evaluate(db, slo)
            print(
                f"slo={slo.id} opened={result['opened_alert_ids']} "
                f"resolved={result['resolved_alert_ids']}",
                flush=True,
            )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    while True:
        run_once()
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
