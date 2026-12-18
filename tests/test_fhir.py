from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.fhir import RecordError, patient_from_bundle, report_to_fhir


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("app.db.DB_PATH", str(tmp_path / "test.db"))
    from app.main import app
    with TestClient(app) as c:
        yield c


def record(cycle_start: date, treatment_code="367336001", cancer="C50.911", extra=()):
    def entry(r):
        return {"resource": r}
    return {"resourceType": "Bundle", "type": "collection", "entry": [
        entry({"resourceType": "Patient", "id": "maya", "birthDate": "1968-03-14",
               "name": [{"family": "Rao", "given": ["Maya"]}]}),
        entry({"resourceType": "Condition", "id": "osa",
               "code": {"coding": [{"system": "http://hl7.org/fhir/sid/icd-10-cm", "code": "G47.33"}]}}),
        entry({"resourceType": "Condition", "id": "bc",
               "clinicalStatus": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/condition-clinical",
                                              "code": "active"}]},
               "code": {"coding": [{"system": "http://hl7.org/fhir/sid/icd-10-cm", "code": cancer}]}}),
        entry({"resourceType": "CarePlan", "id": "cycle2", "status": "active", "title": "AC chemotherapy, cycle 2",
               "category": [{"coding": [{"system": "http://snomed.info/sct", "code": treatment_code}]}],
               "period": {"start": (cycle_start - timedelta(days=21)).isoformat()}}),
        entry({"resourceType": "CarePlan", "id": "cycle3", "status": "active", "title": "AC chemotherapy, cycle 3",
               "category": [{"coding": [{"system": "http://snomed.info/sct", "code": treatment_code}]}],
               "period": {"start": cycle_start.isoformat()}}),
        *map(entry, extra),
    ]}


@pytest.mark.req("REQ-013", "REQ-019")
def test_patient_and_treatment_context_come_from_the_record():
    today = date(2026, 12, 18)
    p = patient_from_bundle(record(today - timedelta(days=9)), today)
    assert p == {"id": "maya", "name": "Maya R.", "age": 58, "diagnosis": "Breast cancer",
                 "treatment": "chemo", "plan": "AC chemotherapy, cycle 3",
                 "cycle_start": "2026-12-09"}
    assert patient_from_bundle(record(today, treatment_code="108290001"), today)["treatment"] == "radiotherapy"


@pytest.mark.req("REQ-019")
@pytest.mark.parametrize("bundle", [
    {"resourceType": "Patient"},
    record(date.today(), cancer="G47.33"),            # no cancer diagnosis
    record(date.today(), treatment_code="00000"),     # no recognisable treatment plan
    record(date.today() + timedelta(days=3)),         # cycle in the future
])
def test_incomplete_records_are_rejected(bundle):
    with pytest.raises(RecordError):
        patient_from_bundle(bundle)


@pytest.mark.req("REQ-013", "REQ-019", "REQ-020")
def test_import_checkin_and_export_round_trip(client):
    r = client.post("/api/fhir/import", json=record(date.today() - timedelta(days=9)))
    assert r.status_code == 200 and r.json()["cycle_day"] == 10 and r.json()["activated"] is False
    client.post("/api/patients/maya/activate")
    # Re-importing updates treatment context but keeps onboarding state.
    assert client.post("/api/fhir/import", json=record(date.today() - timedelta(days=9))).json()["activated"]
    rep = client.post("/api/reports", json={"patient_id": "maya", "answers": {"fever": 38.4, "nausea": 1}}).json()
    assert rep["level"] == "red"
    out = client.get(f"/api/reports/{rep['id']}/fhir").json()
    qr, task = (e["resource"] for e in out["entry"])
    assert qr["resourceType"] == "QuestionnaireResponse" and qr["subject"] == {"reference": "Patient/maya"}
    assert {i["linkId"] for i in qr["item"]} == {"fever", "nausea"}
    assert {"url": "https://github.com/pushkarc20/caresignal/triage-level", "valueCode": "red"} in qr["extension"]
    assert task["priority"] == "stat" and task["status"] == "requested"
    assert "neutropenic" in task["description"]
    assert task["restriction"]["period"]["end"] == rep["respond_by"]
    client.post(f"/api/reports/{rep['id']}/review", json={"action": "Called patient"})
    task = client.get(f"/api/reports/{rep['id']}/fhir").json()["entry"][1]["resource"]
    assert task["status"] == "completed" and task["note"][0]["text"] == "Nurse action: Called patient"


def test_bad_record_returns_422(client):
    assert client.post("/api/fhir/import", json={"resourceType": "Bundle", "entry": []}).status_code == 422
    assert client.get("/api/reports/999/fhir").status_code == 404


def test_report_to_fhir_choice_answers_carry_display():
    rep = {"id": 1, "answers": {"mouth": 2}, "level": "red", "created_at": "2026-12-18T08:00:00+00:00",
           "respond_by": "2026-12-18T09:00:00+00:00", "findings": [{"reason": "Mouth sores: I cannot eat or drink"}]}
    qr = report_to_fhir(rep, "p1")["entry"][0]["resource"]
    assert qr["item"][0]["answer"][0]["valueCoding"]["display"] == "I cannot eat or drink"
