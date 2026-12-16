# SLO Burn Rate Monitor

Multi-window SLO burn-rate alerting over ingested SLI events — the alerting
approach from the Google SRE Workbook, implemented as a small, testable
service instead of a pile of dashboard queries.

**Stack:** Python 3.12 · FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL
(SQLite for local runs) · pytest · ruff · Docker Compose · GitHub Actions

## Why burn rate

Alerting on raw error percentage either pages for noise or sleeps through a
slow bleed. Burn rate normalises by the error budget:

```
burn rate = observed error ratio / allowed error ratio
```

A burn rate of 1 consumes the budget exactly over the SLO window. The
monitor evaluates four windows (fast burn pages, slow burn opens a ticket):

| Window | Threshold | Severity | Meaning (30-day SLO)        |
|--------|-----------|----------|-----------------------------|
| 1h     | 14.4      | page     | budget gone in ~2 days      |
| 6h     | 6         | page     | budget gone in ~5 days      |
| 24h    | 3         | ticket   | budget gone in ~10 days     |
| 72h    | 1         | ticket   | burning exactly at budget   |

## Behaviour worth noting

- **Idempotent ingestion** — events carry an `event_key`; re-sending a batch
  counts duplicates instead of double-counting errors. Future (>5 min skew)
  and >90-day-old events are rejected per item, with reasons.
- **No paging on noise** — a window only fires with at least `min_events`
  samples; below that it reports `sufficient_data: false`.
- **One open alert per (SLO, severity)** — re-evaluating during an incident
  updates the observed burn rate instead of paging twice.
- **Alert lifecycle with audit trail** — `firing → acknowledged → resolved`,
  every transition recorded with actor and note. Unacknowledged alerts
  auto-resolve when the burn recovers; acknowledged ones wait for a human.
- **Error budget accounting** — consumed/remaining budget over the SLO
  window is reported alongside the windows.
- **Optional API key** — set `API_KEY` to require `X-API-Key` on writes;
  unset means local demo mode. Reads stay open.
- **Deterministic evaluation** — `status`/`evaluate` accept an `at`
  timestamp, so backfills and tests don't depend on wall-clock.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head                 # SQLite by default (./slo.db)
python -m scripts.seed               # demo service + fast-burn hour + alerts
uvicorn app.main:app --reload        # http://localhost:8000/docs
```

Or with PostgreSQL and the periodic evaluator:

```bash
docker compose up --build            # API on :8010, worker evaluates every 60s
```

## API sketch

```bash
curl -X POST localhost:8000/services -H 'content-type: application/json' \
  -d '{"name":"checkout-api","description":""}'
curl -X POST localhost:8000/services/1/slos -H 'content-type: application/json' \
  -d '{"name":"availability","target_ratio":0.99,"window_days":30,"min_events":50}'
curl -X POST localhost:8000/slos/1/events:batch -H 'content-type: application/json' \
  -d '{"events":[{"event_key":"req-1","occurred_at":"2026-12-16T11:59:00Z","good":true}]}'
curl localhost:8000/slos/1/status
curl -X POST localhost:8000/slos/1/evaluate -H 'content-type: application/json' -d '{}'
curl 'localhost:8000/alerts?status=firing'
curl -X POST localhost:8000/alerts/1/ack -H 'content-type: application/json' \
  -d '{"actor":"oncall","note":"investigating"}'
```

## Tests

```bash
ruff check app tests scripts migrations
pytest -q
```

CI runs ruff, `alembic upgrade head` and the full suite against
PostgreSQL 16. Tests themselves use in-memory SQLite and a pinned clock.

## Limitations (honest ones)

- Events are stored raw, one row per observation. That is fine for a
  portfolio-scale service and for exact window math, but a high-traffic
  production version would pre-aggregate into minute buckets and expire raw
  rows.
- Windows are single-window thresholds, not the Workbook's paired
  long/short-window confirmation (e.g. 1h + 5m); `min_events` is the noise
  guard here instead.
- No notification delivery (PagerDuty/Slack) — alerts are exposed via the
  API for a notifier to poll. Delivery is a separate concern; see the
  companion webhook/notify projects.
- Single API key for all writers; no per-service credentials or RBAC.
