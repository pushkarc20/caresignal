"""CareSignal API: patient check-ins, triage and the nurse queue."""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db
from . import fhir, simulator
from .triage import (DEFAULT_RULES, SYMPTOMS, InvalidAnswer, InvalidRules, Level,
                     RESPONSE_TARGET_MINUTES, TreatmentContext, grade)

@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    yield


app = FastAPI(title="CareSignal", version="0.3.0", lifespan=lifespan,
              description="Oncology symptom check-in and triage. Demo with fictional data only.")


# ---------- models ----------
class CheckIn(BaseModel):
    patient_id: str
    answers: dict[str, float] = Field(..., examples=[{"fever": 38.3, "nausea": 1}])


class Review(BaseModel):
    action: Literal["Called patient", "Advice sent", "Acknowledged", "Escalated to oncologist"]
    nurse_level: Literal["green", "amber", "red"] | None = None
    note: str | None = Field(None, max_length=500)


class Simulation(BaseModel):
    changes: dict[str, float | int | str] = Field(
        default_factory=dict, examples=[{"fever_threshold_c": 38.3, "version": "1.1.0-draft"}])
    dataset: Literal["history", "live"] = "history"


LEVELS = {"green": Level.GREEN, "amber": Level.AMBER, "red": Level.RED}


# ---------- helpers ----------
def _cycle_day(p, on: date | None = None) -> int:
    return ((on or date.today()) - date.fromisoformat(p["cycle_start"])).days + 1


def _patient(row) -> dict:
    d = dict(row)
    d["cycle_day"] = _cycle_day(row)
    d["activated"] = row["activated_at"] is not None
    return d


def _report(row) -> dict:
    created = datetime.fromisoformat(row["created_at"])
    lvl = Level(row["level"])
    due = created + timedelta(minutes=RESPONSE_TARGET_MINUTES[lvl])
    return {
        "id": row["id"],
        "patient_id": row["patient_id"],
        "patient_name": row["name"],
        "diagnosis": row["diagnosis"],
        "plan": row["plan"],
        "created_at": row["created_at"],
        "cycle_day": row["cycle_day"],
        "answers": json.loads(row["answers"]),
        "level": lvl.label,
        "findings": json.loads(row["findings"]),
        "respond_by": db.iso(due),
        "overdue": row["reviewed_at"] is None and db.now() > due,
        "reviewed_at": row["reviewed_at"],
        "action": row["action"],
        "nurse_level": Level(row["nurse_level"]).label if row["nurse_level"] is not None else None,
        "note": row["note"],
        "rules_version": row["rules_version"],
    }


REPORT_SQL = ("SELECT r.*, p.name, p.diagnosis, p.plan FROM reports r "
              "JOIN patients p ON p.id = r.patient_id")


# ---------- routes ----------
@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/static/index.html")


@app.get("/api/symptoms")
def symptoms():
    return [{"key": s.key, "title": s.title, "question": s.question, "kind": s.kind,
             "options": list(s.options)} for s in SYMPTOMS]


@app.get("/api/patients")
def patients():
    with db.connect() as con:
        return [_patient(r) for r in con.execute("SELECT * FROM patients ORDER BY id")]


@app.post("/api/patients/{pid}/activate")
def activate(pid: str):
    with db.connect() as con:
        p = con.execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
        if not p:
            raise HTTPException(404, "Patient not found")
        if p["activated_at"] is None:
            con.execute("UPDATE patients SET activated_at=? WHERE id=?", (db.iso(db.now()), pid))
        return _patient(con.execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone())


@app.post("/api/reports", status_code=201)
def create_report(body: CheckIn):
    with db.connect() as con:
        p = con.execute("SELECT * FROM patients WHERE id=?", (body.patient_id,)).fetchone()
        if not p:
            raise HTTPException(404, "Patient not found")
        if p["activated_at"] is None:
            raise HTTPException(409, "Patient has not completed onboarding")
        day = _cycle_day(p)
        try:
            result = grade(body.answers, TreatmentContext(p["treatment"], day))
        except InvalidAnswer as e:
            raise HTTPException(422, str(e))
        cur = con.execute(
            "INSERT INTO reports (patient_id, created_at, cycle_day, answers, level, findings,"
            " rules_version) VALUES (?,?,?,?,?,?,?)",
            (p["id"], db.iso(db.now()), day, json.dumps(body.answers), int(result.level),
             json.dumps([{"symptom": f.symptom, "level": f.level.label, "reason": f.reason}
                         for f in result.findings]), DEFAULT_RULES.version),
        )
        return _report(con.execute(REPORT_SQL + " WHERE r.id=?", (cur.lastrowid,)).fetchone())


@app.get("/api/reports")
def list_reports(status: Literal["open", "reviewed", "all"] = "open", patient_id: str | None = None):
    q, args = REPORT_SQL + " WHERE 1=1", []
    if status == "open":
        q += " AND r.reviewed_at IS NULL"
    elif status == "reviewed":
        q += " AND r.reviewed_at IS NOT NULL"
    if patient_id:
        q += " AND r.patient_id=?"
        args.append(patient_id)
    # Triage order: most urgent first, then oldest first within a level.
    q += (" ORDER BY r.level DESC, r.created_at ASC" if status == "open"
          else " ORDER BY COALESCE(r.reviewed_at, r.created_at) DESC")
    with db.connect() as con:
        return [_report(r) for r in con.execute(q, args)]


@app.post("/api/reports/{rid}/review")
def review(rid: int, body: Review):
    with db.connect() as con:
        r = con.execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone()
        if not r:
            raise HTTPException(404, "Report not found")
        nurse_level = LEVELS[body.nurse_level] if body.nurse_level else Level(r["level"])
        con.execute("UPDATE reports SET reviewed_at=?, action=?, nurse_level=?, note=? WHERE id=?",
                    (db.iso(db.now()), body.action, int(nurse_level), body.note, rid))
        return _report(con.execute(REPORT_SQL + " WHERE r.id=?", (rid,)).fetchone())


@app.post("/api/reports/{rid}/reopen")
def reopen(rid: int):
    with db.connect() as con:
        if not con.execute("SELECT 1 FROM reports WHERE id=?", (rid,)).fetchone():
            raise HTTPException(404, "Report not found")
        con.execute("UPDATE reports SET reviewed_at=NULL, action=NULL, nurse_level=NULL, note=NULL"
                    " WHERE id=?", (rid,))
        return _report(con.execute(REPORT_SQL + " WHERE r.id=?", (rid,)).fetchone())


@app.get("/api/metrics")
def metrics():
    """The product metrics from the write-up, computed live from the data."""
    with db.connect() as con:
        pts = con.execute("SELECT * FROM patients").fetchall()
        reps = con.execute("SELECT * FROM reports").fetchall()
    invited = len(pts)
    activated = sum(1 for p in pts if p["activated_at"])
    week_ago = db.now() - timedelta(days=7)
    active_ids = {p["id"] for p in pts if p["activated_at"]}
    weekly = {r["patient_id"] for r in reps if datetime.fromisoformat(r["created_at"]) >= week_ago}
    red_times = [
        (datetime.fromisoformat(r["reviewed_at"]) - datetime.fromisoformat(r["created_at"])).total_seconds() / 60
        for r in reps if r["level"] == Level.RED and r["reviewed_at"]
    ]
    red_reviewed = [r for r in reps if r["level"] == Level.RED and r["reviewed_at"]]
    downgraded = [r for r in red_reviewed if r["nurse_level"] is not None and r["nurse_level"] < r["level"]]
    open_counts = {l.label: 0 for l in Level}
    for r in reps:
        if not r["reviewed_at"]:
            open_counts[Level(r["level"]).label] += 1
    return {
        "activation_rate": round(activated / invited, 3) if invited else None,
        "weekly_adherence": round(len(weekly & active_ids) / len(active_ids), 3) if active_ids else None,
        "median_minutes_to_review_red": round(median(red_times), 1) if red_times else None,
        "over_triage_rate": round(len(downgraded) / len(red_reviewed), 3) if red_reviewed else None,
        "open": open_counts,
        "invited": invited,
        "activated": activated,
    }


# ---------- FHIR: shared patient record in, graded reports out ----------
@app.post("/api/fhir/import")
def fhir_import(bundle: dict):
    """Create or update a patient from a FHIR Bundle (Patient, cancer Condition, treatment CarePlan).

    Treatment type and cycle start come from the record. Onboarding state is kept on update.
    """
    try:
        p = fhir.patient_from_bundle(bundle)
    except fhir.RecordError as e:
        raise HTTPException(422, str(e))
    with db.connect() as con:
        if con.execute("SELECT 1 FROM patients WHERE id=?", (p["id"],)).fetchone():
            con.execute("UPDATE patients SET name=?, age=?, diagnosis=?, treatment=?, plan=?,"
                        " cycle_start=? WHERE id=?",
                        (p["name"], p["age"], p["diagnosis"], p["treatment"], p["plan"],
                         p["cycle_start"], p["id"]))
        else:
            con.execute("INSERT INTO patients (id, name, age, diagnosis, treatment, plan, cycle_start,"
                        " invited_at) VALUES (?,?,?,?,?,?,?,?)",
                        (p["id"], p["name"], p["age"], p["diagnosis"], p["treatment"], p["plan"],
                         p["cycle_start"], db.iso(db.now())))
        return _patient(con.execute("SELECT * FROM patients WHERE id=?", (p["id"],)).fetchone())


@app.get("/api/reports/{rid}/fhir")
def report_fhir(rid: int):
    """A report as a FHIR QuestionnaireResponse plus a nurse Task, ready to write to the record."""
    with db.connect() as con:
        r = con.execute(REPORT_SQL + " WHERE r.id=?", (rid,)).fetchone()
    if not r:
        raise HTTPException(404, "Report not found")
    return fhir.report_to_fhir(_report(r), r["patient_id"])


# ---------- rules and the rule-change simulator ----------
@app.get("/api/rules")
def rules():
    """The triage rule set in force. Every report records the version that graded it."""
    return DEFAULT_RULES.as_dict()


def _dataset(name: str) -> list[simulator.PastReport]:
    if name == "history":
        return simulator.synthetic_history()
    with db.connect() as con:
        rows = con.execute("SELECT r.*, p.treatment FROM reports r "
                           "JOIN patients p ON p.id = r.patient_id").fetchall()
    return [simulator.PastReport(
        str(r["id"]), r["patient_id"], r["treatment"], r["cycle_day"],
        datetime.fromisoformat(r["created_at"]).date(), json.loads(r["answers"]),
        Level(r["nurse_level"]) if r["nurse_level"] is not None else None) for r in rows]


def _run(body: Simulation) -> dict:
    changes = dict(body.changes)
    changes.setdefault("version", DEFAULT_RULES.version + "-proposed")
    try:
        proposed = DEFAULT_RULES.with_changes(**changes)
    except (InvalidRules, TypeError) as e:
        raise HTTPException(422, str(e))
    return simulator.simulate(_dataset(body.dataset), proposed)


DATASET_NAMES = {"history": "synthetic 90-day history (fictional)", "live": "live demo reports"}


@app.post("/api/simulate")
def simulate(body: Simulation):
    """Re-grade past reports under proposed rules and compare with the rules in force."""
    return {"dataset": DATASET_NAMES[body.dataset], **_run(body)}


@app.post("/api/simulate/report", response_class=PlainTextResponse)
def simulate_report(body: Simulation):
    """The same comparison as a Markdown change-impact summary for the change request."""
    return simulator.to_markdown(_run(body), DATASET_NAMES[body.dataset])


app.mount("/static", StaticFiles(directory=Path(__file__).parent.parent / "static"), name="static")
