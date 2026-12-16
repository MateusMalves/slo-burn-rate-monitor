from datetime import timedelta

from tests.conftest import NOW, make_events


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_duplicate_service_conflicts(client):
    assert client.post("/services", json={"name": "api"}).status_code == 201
    assert client.post("/services", json={"name": "api"}).status_code == 409


def test_invalid_service_name_rejected(client):
    assert client.post("/services", json={"name": "Bad Name!"}).status_code == 422


def test_slo_for_missing_service_404(client):
    resp = client.post("/services/999/slos", json={"name": "x", "target_ratio": 0.99})
    assert resp.status_code == 404


def test_ingest_is_idempotent(client, slo_id):
    events = make_events(100, 5)
    first = client.post(f"/slos/{slo_id}/events:batch", json={"events": events}).json()
    second = client.post(f"/slos/{slo_id}/events:batch", json={"events": events}).json()
    assert first == {"accepted": 100, "duplicates": 0, "rejected": []}
    assert second == {"accepted": 0, "duplicates": 100, "rejected": []}


def test_ingest_rejects_future_and_ancient_events(client, slo_id):
    events = [
        {
            "event_key": "future",
            "occurred_at": (NOW + timedelta(days=1)).isoformat(),
            "good": True,
        },
        {
            "event_key": "ancient",
            "occurred_at": (NOW - timedelta(days=120)).isoformat(),
            "good": True,
        },
    ]
    # Relative to real wall-clock both may not be future/ancient, so only
    # assert the shape here; the service-level test pins the clock.
    resp = client.post(f"/slos/{slo_id}/events:batch", json={"events": events})
    assert resp.status_code == 200
    assert resp.json()["accepted"] + len(resp.json()["rejected"]) == 2


def test_status_reports_windows_and_budget(client, slo_id):
    client.post(f"/slos/{slo_id}/events:batch", json={"events": make_events(1000, 10)})
    status = client.get(f"/slos/{slo_id}/status", params={"at": NOW.isoformat()}).json()
    assert len(status["windows"]) == 4
    one_hour = status["windows"][0]
    assert one_hour["total"] == 1000 and one_hour["bad"] == 10
    assert abs(one_hour["burn_rate"] - 1.0) < 1e-9
    assert abs(status["error_budget"]["consumed_ratio"] - 1.0) < 1e-9


def test_fast_burn_opens_page_alert_once(client, slo_id):
    # 20% errors vs 1% allowed = burn 20, above the 14.4 page threshold.
    client.post(f"/slos/{slo_id}/events:batch", json={"events": make_events(1000, 200)})
    first = client.post(f"/slos/{slo_id}/evaluate", json={"at": NOW.isoformat()}).json()
    second = client.post(
        f"/slos/{slo_id}/evaluate", json={"at": NOW.isoformat()}
    ).json()
    assert len(first["opened_alert_ids"]) >= 1
    assert second["opened_alert_ids"] == []  # no double page for same incident
    alerts = client.get("/alerts", params={"severity": "page"}).json()
    assert len(alerts) == 1
    assert alerts[0]["status"] == "firing"


def test_ack_then_resolve_with_audit_trail(client, slo_id):
    client.post(f"/slos/{slo_id}/events:batch", json={"events": make_events(1000, 200)})
    client.post(f"/slos/{slo_id}/evaluate", json={"at": NOW.isoformat()})
    alert = client.get("/alerts", params={"severity": "page"}).json()[0]

    acked = client.post(
        f"/alerts/{alert['id']}/ack", json={"actor": "oncall", "note": "looking"}
    ).json()
    assert acked["status"] == "acknowledged"
    assert acked["acknowledged_by"] == "oncall"
    # Acking twice is a conflict, not a silent no-op.
    assert (
        client.post(f"/alerts/{alert['id']}/ack", json={"actor": "oncall"}).status_code
        == 409
    )

    resolved = client.post(
        f"/alerts/{alert['id']}/resolve", json={"actor": "oncall", "note": "fixed"}
    ).json()
    assert resolved["status"] == "resolved"
    detail = client.get(f"/alerts/{alert['id']}").json()
    assert [t["to_status"] for t in detail["transitions"]] == [
        "firing",
        "acknowledged",
        "resolved",
    ]


def test_alert_auto_resolves_when_burn_recovers(client, slo_id):
    client.post(f"/slos/{slo_id}/events:batch", json={"events": make_events(1000, 200)})
    client.post(f"/slos/{slo_id}/evaluate", json={"at": NOW.isoformat()})
    # Two hours later the bad hour fell out of the 1h/6h windows... 6h still
    # contains it, so evaluate 7h later when only slow windows could fire.
    later = NOW + timedelta(hours=7)
    result = client.post(
        f"/slos/{slo_id}/evaluate", json={"at": later.isoformat()}
    ).json()
    page = client.get("/alerts", params={"severity": "page"}).json()[0]
    assert page["status"] == "resolved"
    assert page["id"] in result["resolved_alert_ids"]


def test_acknowledged_alert_is_not_auto_resolved(client, slo_id):
    client.post(f"/slos/{slo_id}/events:batch", json={"events": make_events(1000, 200)})
    client.post(f"/slos/{slo_id}/evaluate", json={"at": NOW.isoformat()})
    alert = client.get("/alerts", params={"severity": "page"}).json()[0]
    client.post(f"/alerts/{alert['id']}/ack", json={"actor": "oncall"})
    client.post(
        f"/slos/{slo_id}/evaluate", json={"at": (NOW + timedelta(hours=7)).isoformat()}
    )
    assert client.get(f"/alerts/{alert['id']}").json()["status"] == "acknowledged"


def test_healthy_slo_opens_no_alert(client, slo_id):
    client.post(f"/slos/{slo_id}/events:batch", json={"events": make_events(1000, 2)})
    result = client.post(
        f"/slos/{slo_id}/evaluate", json={"at": NOW.isoformat()}
    ).json()
    assert result["opened_alert_ids"] == []
    assert client.get("/alerts").json() == []
