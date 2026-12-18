import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("app.db.DB_PATH", str(tmp_path / "test.db"))
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.mark.req("REQ-009")
def test_seeded_queue_is_sorted_by_urgency(client):
    reps = client.get("/api/reports").json()
    order = {"red": 0, "amber": 1, "green": 2}
    assert [order[r["level"]] for r in reps] == sorted(order[r["level"]] for r in reps)
    assert all(r["reviewed_at"] is None for r in reps)


@pytest.mark.req("REQ-001", "REQ-009", "REQ-013")
def test_checkin_flow_creates_red_report_on_top(client):
    # p1 is a seeded chemo patient in the nadir window
    p1 = next(p for p in client.get("/api/patients").json() if p["id"] == "p1")
    assert p1["treatment"] == "chemo" and 5 <= p1["cycle_day"] <= 14
    r = client.post("/api/reports", json={"patient_id": "p1", "answers": {"fever": 38.4, "nausea": 1}})
    assert r.status_code == 201
    body = r.json()
    assert body["level"] == "red"
    assert client.get("/api/reports").json()[0]["level"] == "red"


@pytest.mark.req("REQ-012", "REQ-018")
def test_unactivated_patient_must_onboard_first(client):
    r = client.post("/api/reports", json={"patient_id": "p4", "answers": {"fatigue": 0}})
    assert r.status_code == 409
    before = client.get("/api/metrics").json()["activated"]
    assert client.post("/api/patients/p4/activate").json()["activated"] is True
    assert client.get("/api/metrics").json()["activated"] == before + 1
    assert client.post("/api/reports", json={"patient_id": "p4", "answers": {"fatigue": 0}}).status_code == 201


@pytest.mark.req("REQ-006")
def test_invalid_answer_returns_422(client):
    r = client.post("/api/reports", json={"patient_id": "p1", "answers": {"nausea": 7}})
    assert r.status_code == 422


@pytest.mark.req("REQ-011", "REQ-018")
def test_review_downgrade_counts_as_over_triage(client):
    rid = client.post("/api/reports", json={"patient_id": "p1", "answers": {"fever": 38.4}}).json()["id"]
    r = client.post(f"/api/reports/{rid}/review", json={"action": "Called patient", "nurse_level": "amber"})
    assert r.json()["nurse_level"] == "amber"
    assert rid not in [x["id"] for x in client.get("/api/reports").json()]
    m = client.get("/api/metrics").json()
    assert m["over_triage_rate"] > 0
    assert m["median_minutes_to_review_red"] is not None
    client.post(f"/api/reports/{rid}/reopen")
    assert rid in [x["id"] for x in client.get("/api/reports").json()]


def test_frontend_is_served(client):
    assert client.get("/static/index.html").status_code == 200
    assert "app.js" in client.get("/", follow_redirects=True).text
