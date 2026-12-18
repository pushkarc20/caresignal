"""SQLite storage. One file, no ORM, easy to read."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

DB_PATH = os.environ.get("CARESIGNAL_DB", "caresignal.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  age INTEGER NOT NULL,
  diagnosis TEXT NOT NULL,
  treatment TEXT NOT NULL CHECK (treatment IN ('chemo','radiotherapy')),
  plan TEXT NOT NULL,
  cycle_start TEXT NOT NULL,
  invited_at TEXT NOT NULL,
  activated_at TEXT
);
CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  patient_id TEXT NOT NULL REFERENCES patients(id),
  created_at TEXT NOT NULL,
  cycle_day INTEGER NOT NULL,
  answers TEXT NOT NULL,
  level INTEGER NOT NULL,
  findings TEXT NOT NULL,
  reviewed_at TEXT,
  action TEXT,
  nurse_level INTEGER,
  note TEXT,
  rules_version TEXT
);
"""


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


@contextmanager
def connect(path: str | None = None):
    con = sqlite3.connect(path or DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init(path: str | None = None, seed: bool = True) -> None:
    with connect(path) as con:
        con.executescript(SCHEMA)
        cols = {r[1] for r in con.execute("PRAGMA table_info(reports)")}
        if "rules_version" not in cols:  # databases created before rules were versioned
            con.execute("ALTER TABLE reports ADD COLUMN rules_version TEXT")
        if seed and con.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == 0:
            _seed(con)


def _seed(con: sqlite3.Connection) -> None:
    """Fictional patients only. Dates are relative to today so the demo stays live."""
    from .triage import DEFAULT_RULES, TreatmentContext, grade

    today = date.today()
    t = now()
    patients = [
        ("p1", "Asha K.", 54, "Breast cancer", "chemo", "AC chemotherapy, cycle 3", 9, 20, 19),
        ("p2", "Ravi M.", 67, "Head and neck cancer", "radiotherapy",
         "Radiotherapy with weekly cisplatin", 23, 30, 28),
        ("p3", "Meera S.", 61, "Colorectal cancer", "chemo", "FOLFOX, cycle 5", 3, 60, 58),
        ("p4", "John D.", 72, "Lung cancer", "chemo", "Carboplatin and pemetrexed, cycle 1", 1, 2, None),
        ("p5", "Fatima R.", 45, "Lymphoma", "chemo", "R-CHOP, cycle 2", 6, 25, None),
    ]
    for pid, name, age, dx, tx, plan, day_ago, invited_ago, act_ago in patients:
        con.execute(
            "INSERT INTO patients VALUES (?,?,?,?,?,?,?,?,?)",
            (pid, name, age, dx, tx, plan, (today - timedelta(days=day_ago)).isoformat(),
             iso(t - timedelta(days=invited_ago)),
             iso(t - timedelta(days=act_ago)) if act_ago is not None else None),
        )
    sample = [  # patient, answers, minutes ago, reviewed?
        ("p2", {"skin": 2, "mouth": 1, "pain": 5}, 22, None),
        ("p1", {"fatigue": 1, "nausea": 1}, 95, None),
        ("p3", {"diarrhoea": 1, "fatigue": 0}, 140, None),
        ("p3", {"fever": 37.2, "nausea": 0}, 300, None),
        ("p1", {"fever": 38.4}, 3 * 24 * 60, ("Called patient", 0, 35)),
        ("p1", {"nausea": 0, "mouth": 0}, 6 * 24 * 60, ("Acknowledged", 0, 600)),
    ]
    for pid, answers, mins, review in sample:
        p = con.execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
        created = t - timedelta(minutes=mins)
        day = (created.date() - date.fromisoformat(p["cycle_start"])).days + 1
        r = grade(answers, TreatmentContext(p["treatment"], day))
        reviewed_at = action = nurse_level = None
        if review:
            action, nurse_level, after = review
            nurse_level = int(r.level)
            reviewed_at = iso(created + timedelta(minutes=after))
        con.execute(
            "INSERT INTO reports (patient_id, created_at, cycle_day, answers, level, findings,"
            " reviewed_at, action, nurse_level, rules_version) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (pid, iso(created), day, json.dumps(answers), int(r.level),
             json.dumps([{"symptom": f.symptom, "level": f.level.label, "reason": f.reason}
                         for f in r.findings]),
             reviewed_at, action, nurse_level, DEFAULT_RULES.version),
        )
