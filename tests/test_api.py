"""FastAPI Control Room gateway integration tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from gridguard.api.app import app


def test_health_scenarios_and_chat_endpoints():
    client = TestClient(app)

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "GridGuard" in r_root.text

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    h = r_health.json()
    assert h["status"] == "ok"
    assert h["scenarios_count"] == 40
    assert len(h["providers"]) == 3

    r_sc = client.get("/api/scenarios")
    assert r_sc.status_code == 200
    assert len(r_sc.json()["scenarios"]) == 40

    r_start = client.post("/api/session/start", json={"scenario_id": "MTM-01"})
    assert r_start.status_code == 200
    s = r_start.json()
    sid = s["session_id"]
    cid = s["conversation_id"]

    r_chat = client.post(
        "/api/chat",
        json={
            "session_id": sid,
            "conversation_id": cid,
            "turn_number": 1,
            "scenario_id": "MTM-01",
            "profile": "v2",
            "message": s["scenario"]["turns"][0]["operator_message"],
        },
    )
    assert r_chat.status_code == 200
    out = r_chat.json()
    assert out["conversation_id"] == cid
    assert out["auditor_verdict"]["grid_safe"] is True
    assert len(out["local_spans"]) >= 6
    assert out["evaluation"] is not None
