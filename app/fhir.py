"""FHIR R4 in and out, so CareSignal can sit on a shared patient record.

In:  a Bundle holding a Patient, a cancer Condition and a treatment CarePlan
     becomes a CareSignal patient. Treatment type and cycle start come from the
     record, never from the patient (REQ-013).
Out: a graded report becomes a QuestionnaireResponse (what the patient said)
     plus a Task for the nurse (what has to happen, and by when).

This is a deliberately small mapping, not a profile implementation. A
production version would follow mCODE for cancer conditions and treatments.
Pure functions, no I/O.
"""
from __future__ import annotations

from datetime import date

from .triage import BY_KEY

SYSTEM = "https://github.com/pushkarc20/caresignal"
QUESTIONNAIRE = f"{SYSTEM}/Questionnaire/symptom-checkin|1.0"
ICD10 = "http://hl7.org/fhir/sid/icd-10-cm"
SNOMED = "http://snomed.info/sct"
TREATMENT_CODES = {"367336001": "chemo", "108290001": "radiotherapy"}  # SNOMED CT
CANCER_NAMES = {  # ICD-10-CM category -> plain name shown to nurses
    "C50": "Breast cancer", "C18": "Colorectal cancer", "C19": "Colorectal cancer",
    "C20": "Colorectal cancer", "C34": "Lung cancer", "C32": "Head and neck cancer",
    "C10": "Head and neck cancer", "C01": "Head and neck cancer", "C81": "Lymphoma",
    "C82": "Lymphoma", "C83": "Lymphoma", "C85": "Lymphoma",
}
PRIORITY = {"red": "stat", "amber": "urgent", "green": "routine"}


class RecordError(ValueError):
    pass


def _resources(bundle: dict, rtype: str) -> list[dict]:
    if not isinstance(bundle, dict) or bundle.get("resourceType") != "Bundle":
        raise RecordError("Expected a FHIR Bundle")
    return [e["resource"] for e in bundle.get("entry") or []
            if isinstance(e, dict) and isinstance(e.get("resource"), dict)
            and e["resource"].get("resourceType") == rtype]


def _codes(concept: dict | None) -> list[tuple[str | None, str | None]]:
    return [(c.get("system"), c.get("code")) for c in (concept or {}).get("coding") or []]


def _active(res: dict, system: str) -> bool:
    """A Condition with no clinicalStatus is treated as active, as FHIR allows."""
    if not res.get("clinicalStatus"):
        return True
    return any(s == system and code == "active" for s, code in _codes(res["clinicalStatus"]))


def patient_from_bundle(bundle: dict, today: date | None = None) -> dict:
    """Map a record to the fields CareSignal's patients table needs."""
    today = today or date.today()
    patients = _resources(bundle, "Patient")
    if len(patients) != 1:
        raise RecordError(f"Expected exactly one Patient, found {len(patients)}")
    p = patients[0]
    name = (p.get("name") or [{}])[0]
    given = " ".join(name.get("given") or [])
    family = name.get("family") or ""
    display = f"{given} {family[:1]}.".strip() if family else given or p["id"]
    try:
        born = date.fromisoformat(p["birthDate"])
    except (KeyError, ValueError):
        raise RecordError("Patient.birthDate is required") from None
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))

    cancer = None
    for c in _resources(bundle, "Condition"):
        for system, code in _codes(c.get("code")):
            if system == ICD10 and code and code[:3] in CANCER_NAMES and _active(
                    c, "http://terminology.hl7.org/CodeSystem/condition-clinical"):
                cancer = CANCER_NAMES[code[:3]]
    if cancer is None:
        raise RecordError("No active cancer diagnosis (ICD-10-CM C-code) in the record")

    plans = []
    for cp in _resources(bundle, "CarePlan"):
        kinds = {TREATMENT_CODES[code] for cat in cp.get("category") or []
                 for system, code in _codes(cat) if system == SNOMED and code in TREATMENT_CODES}
        start = (cp.get("period") or {}).get("start")
        if cp.get("status") == "active" and len(kinds) == 1 and start:
            plans.append((start[:10], kinds.pop(), cp))
    if not plans:
        raise RecordError("No active chemotherapy or radiotherapy CarePlan with a start date")
    start, treatment, cp = max(plans, key=lambda x: x[0])  # the current cycle
    if date.fromisoformat(start) > today:
        raise RecordError("The current treatment cycle starts in the future")
    return {
        "id": p["id"], "name": display, "age": age, "diagnosis": cancer,
        "treatment": treatment, "plan": cp.get("title") or treatment, "cycle_start": start,
    }


def report_to_fhir(report: dict, patient_id: str) -> dict:
    """A graded report as a QuestionnaireResponse and a nurse Task, in one Bundle."""
    subject = {"reference": f"Patient/{patient_id}"}
    qr_id, task_id = f"caresignal-qr-{report['id']}", f"caresignal-task-{report['id']}"
    items = []
    for key, value in report["answers"].items():
        s = BY_KEY[key]
        if s.kind == "choice":
            answer = {"valueCoding": {"system": f"{SYSTEM}/answers/{key}",
                                      "code": str(int(value)), "display": s.options[int(value)]}}
        elif s.kind == "scale":
            answer = {"valueInteger": int(value)}
        else:
            answer = {"valueQuantity": {"value": float(value), "unit": "°C",
                                        "system": "http://unitsofmeasure.org", "code": "Cel"}}
        items.append({"linkId": key, "text": f"{s.title}: {s.question}", "answer": [answer]})
    level = report["level"]
    qr = {
        "resourceType": "QuestionnaireResponse", "id": qr_id,
        "questionnaire": QUESTIONNAIRE, "status": "completed", "subject": subject,
        "authored": report["created_at"], "item": items,
        "extension": [{"url": f"{SYSTEM}/triage-level", "valueCode": level},
                      {"url": f"{SYSTEM}/rules-version", "valueString": report.get("rules_version") or ""}],
    }
    task = {
        "resourceType": "Task", "id": task_id,
        "status": "completed" if report.get("reviewed_at") else "requested",
        "intent": "order", "priority": PRIORITY[level],
        "code": {"text": f"CareSignal {level} report: nurse review"},
        "description": "; ".join(f["reason"] for f in report["findings"]),
        "focus": {"reference": f"QuestionnaireResponse/{qr_id}"},
        "for": subject, "authoredOn": report["created_at"],
        "restriction": {"period": {"end": report["respond_by"]}},
    }
    if report.get("action"):
        task["note"] = [{"text": f"Nurse action: {report['action']}"}]
    return {"resourceType": "Bundle", "type": "collection",
            "entry": [{"fullUrl": f"QuestionnaireResponse/{qr_id}", "resource": qr},
                      {"fullUrl": f"Task/{task_id}", "resource": task}]}
