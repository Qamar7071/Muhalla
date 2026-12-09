"""Smoke tests for the dashboard API."""
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_health_and_state():
    client.post("/run/reset", json={"seed": 2})
    assert client.get("/health").json()["ok"]
    s = client.get("/state").json()
    assert s["day"] == 0 and len(s["agents"]) == 20 and s["money"]["ok"]


def test_next_day_inject_and_reads():
    client.post("/run/reset", json={"seed": 2})
    assert client.post("/events/inject", json={"kind": "earthquake", "severity": 2}).json()["ok"]
    r = client.post("/day/next").json()
    assert r["ok"] and r["data"]["day"] == 1
    assert client.get("/agents/10").json()["role_key"] == "nurse"
    assert client.get("/agents/99").status_code == 404
    assert isinstance(client.get("/ledger?day=1").json(), list)
    assert any(ev["kind"] == "disaster" for ev in client.get("/events").json())
    assert len(client.get("/town").json()["buildings"]) > 20
    assert len(client.get("/metrics").json()) == 2
    assert client.post("/events/inject", json={"kind": "meteor"}).status_code == 400


def test_reset_with_scenario():
    info = client.post("/run/reset", json={"scenario": "earthquake_day3"}).json()
    assert info["scenario"] == "earthquake_day3" and info["day"] == 0
