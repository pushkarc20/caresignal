from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import db
from app.simulator import PastReport, simulate, synthetic_history, to_markdown
from app.triage import DEFAULT_RULES, InvalidRules, Level, TreatmentContext, grade


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("app.db.DB_PATH", str(tmp_path / "test.db"))
    from app.main import app
    with TestClient(app) as c:
        yield c


# ---------- rule set ----------
@pytest.mark.req("REQ-003")
def test_rule_set_controls_fever_levels():
    rt = TreatmentContext("radiotherapy", 10)
    chemo_late = TreatmentContext("chemo", 18)
    assert grade({"fever": 38.3}, rt).level is Level.AMBER
    assert grade({"fever": 38.3}, rt, DEFAULT_RULES.with_changes(radiotherapy_fever="red")).level is Level.RED
    amber_rules = DEFAULT_RULES.with_changes(chemo_fever_outside_nadir="amber")
    assert grade({"fever": 38.3}, chemo_late, amber_rules).level is Level.AMBER
    # Inside the nadir window a chemotherapy fever stays red whatever that setting says.
    assert grade({"fever": 38.3}, TreatmentContext("chemo", 9), amber_rules).level is Level.RED


@pytest.mark.req("REQ-005")
def test_rule_set_controls_pain_cut_offs():
    rules = DEFAULT_RULES.with_changes(pain_red_from=8)
    assert grade({"pain": 7}, TreatmentContext("chemo", 2), rules).level is Level.AMBER


@pytest.mark.req("REQ-015")
@pytest.mark.parametrize("changes", [
    {"fever_threshold_c": 37.0},                       # below borderline
    {"nadir_start_day": 15, "nadir_end_day": 10},      # window back to front
    {"pain_amber_from": 8, "pain_red_from": 6},        # bands crossed
    {"radiotherapy_fever": "purple"},
    {"no_such_setting": 1},
])
def test_inconsistent_rule_sets_are_rejected(changes):
    with pytest.raises(InvalidRules):
        DEFAULT_RULES.with_changes(**changes)


# ---------- simulator ----------
def test_synthetic_history_is_deterministic_and_reviewed():
    a, b = synthetic_history(today=date(2026, 12, 1)), synthetic_history(today=date(2026, 12, 1))
    assert a == b and len(a) == 600
    assert all(r.nurse_level is not None for r in a)


def test_synthetic_history_is_the_same_in_every_process():
    import os, subprocess, sys
    code = ("from datetime import date; from app.simulator import synthetic_history as h; "
            "print(repr(h(today=date(2026, 12, 1))))")
    outs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                           env={**os.environ, "PYTHONHASHSEED": seed}).stdout for seed in ("1", "2")}
    assert len(outs) == 1


@pytest.mark.req("REQ-016")
def test_unchanged_rules_change_nothing():
    r = simulate(synthetic_history(), DEFAULT_RULES)
    assert r["changed_total"] == 0 and r["changes"] == {}
    assert r["baseline"]["counts"] == r["proposed"]["counts"]
    assert r["safety"]["status"] == "pass"


@pytest.mark.req("REQ-016")
def test_raising_fever_threshold_is_blocked_when_it_drops_confirmed_reds():
    r = simulate(synthetic_history(), DEFAULT_RULES.with_changes(fever_threshold_c=38.3))
    assert r["proposed"]["counts"]["red"] < r["baseline"]["counts"]["red"]
    assert r["safety"]["status"] == "blocked"
    assert r["safety"]["newly_missed_confirmed_red"] > 0
    # The reports that cause the block are listed first.
    assert r["changed"][0]["nurse_level"] == "red" and r["changed"][0]["from"] == "red"


@pytest.mark.req("REQ-016")
def test_safety_gate_counts_only_nurse_confirmed_reds():
    today = date(2026, 12, 1)
    reports = [
        PastReport("a", "x", "chemo", 18, today, {"fever": 38.1}, Level.AMBER),  # nurse downgraded
        PastReport("b", "x", "chemo", 18, today, {"fever": 38.1}, None),         # never reviewed
    ]
    r = simulate(reports, DEFAULT_RULES.with_changes(chemo_fever_outside_nadir="amber"))
    assert r["changed_total"] == 2
    assert r["safety"]["status"] == "pass"
    assert r["baseline"]["over_triage_rate"] == 1.0 and r["proposed"]["over_triage_rate"] is None


@pytest.mark.req("REQ-017")
def test_change_summary_markdown():
    r = simulate(synthetic_history(), DEFAULT_RULES.with_changes(version="1.1.0", radiotherapy_fever="red"))
    md = to_markdown(r, "synthetic history")
    assert md.startswith("# Triage rule change impact: 1.0.0 → 1.1.0")
    assert "`radiotherapy_fever`: amber → red" in md
    assert "**PASS.**" in md and "Sign-off required" in md


# ---------- API ----------
@pytest.mark.req("REQ-014")
def test_every_report_records_the_rule_version(client):
    r = client.post("/api/reports", json={"patient_id": "p1", "answers": {"fatigue": 0}}).json()
    assert r["rules_version"] == DEFAULT_RULES.version == client.get("/api/rules").json()["version"]
    assert all(x["rules_version"] == DEFAULT_RULES.version for x in client.get("/api/reports?status=all").json())


@pytest.mark.req("REQ-016", "REQ-017")
def test_simulate_endpoints(client):
    r = client.post("/api/simulate", json={"changes": {"pain_red_from": 8}})
    assert r.status_code == 200 and r.json()["safety"]["status"] == "blocked"
    live = client.post("/api/simulate", json={"changes": {}, "dataset": "live"}).json()
    assert live["reports"] == 6 and live["changed_total"] == 0
    md = client.post("/api/simulate/report", json={"changes": {"radiotherapy_fever": "red"}})
    assert md.status_code == 200 and md.text.startswith("# Triage rule change impact")


@pytest.mark.req("REQ-015")
def test_simulate_rejects_bad_rules(client):
    r = client.post("/api/simulate", json={"changes": {"pain_amber_from": 9, "pain_red_from": 5}})
    assert r.status_code == 422


@pytest.mark.req("REQ-009")
def test_oldest_first_within_a_level(client):
    first = client.post("/api/reports", json={"patient_id": "p3", "answers": {"pain": 8}}).json()
    second = client.post("/api/reports", json={"patient_id": "p1", "answers": {"pain": 9}}).json()
    reds = [x["id"] for x in client.get("/api/reports").json() if x["level"] == "red"]
    assert reds.index(first["id"]) < reds.index(second["id"])


@pytest.mark.req("REQ-010", "REQ-008")
def test_red_report_past_its_target_is_overdue(client):
    rid = client.post("/api/reports", json={"patient_id": "p1", "answers": {"pain": 9}}).json()["id"]
    with db.connect() as con:
        old = datetime.now(timezone.utc) - timedelta(minutes=61)
        con.execute("UPDATE reports SET created_at=? WHERE id=?", (db.iso(old), rid))
    r = next(x for x in client.get("/api/reports").json() if x["id"] == rid)
    assert r["overdue"] is True
    assert datetime.fromisoformat(r["respond_by"]) - datetime.fromisoformat(r["created_at"]) == timedelta(minutes=60)


@pytest.mark.req("REQ-013")
def test_cycle_day_comes_from_the_record_not_the_patient(client):
    r = client.post("/api/reports", json={"patient_id": "p1", "answers": {"fever": 38.2},
                                          "cycle_day": 30, "treatment": "radiotherapy"})
    assert r.status_code == 201
    p1 = next(p for p in client.get("/api/patients").json() if p["id"] == "p1")
    assert r.json()["cycle_day"] == p1["cycle_day"]
    assert r.json()["level"] == "red"


# ---------- traceability ----------
def test_traceability_matrix_is_complete_and_current():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parent.parent / "scripts" / "trace.py"
    spec = importlib.util.spec_from_file_location("trace", path)
    trace = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(trace)
    text, errors = trace.build()
    assert errors == []
    assert trace.OUT.read_text() == text, "Run: python scripts/trace.py"
