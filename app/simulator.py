"""Rule-change simulator.

A clinic lead proposes new triage thresholds. The simulator re-grades past
check-ins under the current rules and the proposal, and reports what would
change: red volume (nurse workload), over-triage, and, most importantly, any
report a nurse confirmed as red that the proposal would no longer flag red.

Pure functions, no I/O. The synthetic history below is fictional and exists
only so the simulator has a realistic volume of reviewed reports to work on.
"""
from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from .triage import DEFAULT_RULES, SYMPTOMS, Level, RuleSet, TreatmentContext, grade


@dataclass(frozen=True)
class PastReport:
    id: str
    patient: str
    treatment: str
    cycle_day: int
    created_on: date
    answers: dict
    nurse_level: Level | None  # the nurse's final grade, if reviewed


# ---------- synthetic history ----------
def _reference_nurse_grade(rng: random.Random, answers: dict, ctx: TreatmentContext) -> Level:
    """How a (fictional) nurse team graded each report after the call.

    Stated openly so nobody mistakes it for real outcome data: nurses agree with
    the engine on most symptoms, confirm nadir fevers and high fevers on chemo,
    downgrade about half of low fevers outside the nadir window, and downgrade
    some severe-pain and fatigue reports after talking to the patient.
    """
    worst = Level.GREEN
    for key, v in answers.items():
        if key == "fever":
            if v >= 38.0 and ctx.treatment == "chemo":
                in_nadir = 5 <= ctx.cycle_day <= 14
                lvl = Level.RED if (in_nadir or v >= 38.5 or rng.random() < 0.5) else Level.AMBER
            elif v >= 38.0:
                lvl = Level.RED if (v >= 38.6 and rng.random() < 0.4) else Level.AMBER
            elif v >= 37.5:
                lvl = Level.AMBER if rng.random() < 0.6 else Level.GREEN
            else:
                lvl = Level.GREEN
        elif key == "pain":
            lvl = (Level.RED if v >= 8 or (v == 7 and rng.random() < 0.6) else
                   Level.AMBER if v >= 4 else Level.GREEN)
        else:
            lvl = Level(int(v))
            if key == "fatigue" and lvl == Level.RED and rng.random() < 0.3:
                lvl = Level.AMBER
        worst = max(worst, lvl)
    return worst


def synthetic_history(n: int = 600, days: int = 90, seed: int = 2026,
                      today: date | None = None) -> list[PastReport]:
    """A deterministic, fictional 90-day history of reviewed check-ins."""
    rng = random.Random(seed)
    today = today or date.today()
    cohort = [(f"H{i:02d}", "chemo" if rng.random() < 0.7 else "radiotherapy") for i in range(1, 61)]
    keys = [s.key for s in SYMPTOMS]
    weights = [14, 16, 10, 8, 18, 12, 8, 4]  # fever, nausea, diarrhoea, mouth, fatigue, pain, skin, breath
    out = []
    for i in range(n):
        pid, tx = rng.choice(cohort)
        day = rng.randint(1, 21 if tx == "chemo" else 35)
        chosen = set()
        while len(chosen) < rng.choice((1, 1, 2, 2, 3)):
            chosen.add(rng.choices(keys, weights)[0])
        answers = {}
        for k in sorted(chosen):  # sorted: set order varies between runs
            if k == "fever":
                answers[k] = round(rng.choice((rng.uniform(36.4, 37.4), rng.uniform(36.4, 37.4),
                                               rng.uniform(37.4, 38.2), rng.uniform(37.9, 39.2))), 1)
            elif k == "pain":
                answers[k] = rng.choices(range(11), [3, 6, 9, 10, 10, 9, 8, 6, 4, 2, 1])[0]
            else:
                answers[k] = rng.choices((0, 1, 2), (60, 30, 10))[0]
        ctx = TreatmentContext(tx, day)
        out.append(PastReport(f"S{i + 1:04d}", pid, tx, day,
                              today - timedelta(days=rng.randint(0, days - 1)), answers,
                              _reference_nurse_grade(rng, answers, ctx)))
    return out


# ---------- simulation ----------
def _stats(levels: list[Level], reports: list[PastReport], weeks: float) -> dict:
    c = Counter(l.label for l in levels)
    reviewed = [(l, r.nurse_level) for l, r in zip(levels, reports) if r.nurse_level is not None]
    red_reviewed = [(l, n) for l, n in reviewed if l == Level.RED]
    return {
        "counts": {l.label: c.get(l.label, 0) for l in Level},
        "red_per_week": round(c.get("red", 0) / weeks, 1),
        "over_triage_rate": (round(sum(1 for _, n in red_reviewed if n < Level.RED) / len(red_reviewed), 3)
                             if red_reviewed else None),
        "missed_confirmed_red": sum(1 for l, n in reviewed if n == Level.RED and l < Level.RED),
        "under_triaged": sum(1 for l, n in reviewed if n > l),
    }


def simulate(reports: list[PastReport], proposed: RuleSet,
             baseline: RuleSet = DEFAULT_RULES, max_changed: int = 25) -> dict:
    """Re-grade every report under both rule sets and compare."""
    base_lv, prop_lv, changed = [], [], []
    for r in reports:
        ctx = TreatmentContext(r.treatment, r.cycle_day)
        b, p = grade(r.answers, ctx, baseline), grade(r.answers, ctx, proposed)
        base_lv.append(b.level)
        prop_lv.append(p.level)
        if b.level != p.level:
            changed.append({
                "id": r.id, "patient": r.patient, "treatment": r.treatment, "cycle_day": r.cycle_day,
                "answers": r.answers, "from": b.level.label, "to": p.level.label,
                "nurse_level": r.nurse_level.label if r.nurse_level is not None else None,
                "reason_now": b.findings[0].reason, "reason_proposed": p.findings[0].reason,
            })
    dates = [r.created_on for r in reports]
    weeks = max(((max(dates) - min(dates)).days + 1) / 7, 1) if dates else 1
    base, prop = _stats(base_lv, reports, weeks), _stats(prop_lv, reports, weeks)
    transitions = Counter(f"{c['from']}->{c['to']}" for c in changed)
    newly_missed = sum(1 for c in changed if c["nurse_level"] == "red" and c["from"] == "red")
    # A proposal that stops flagging even one nurse-confirmed red report is blocked:
    # the change record must then argue it explicitly before clinical sign-off.
    changed.sort(key=lambda c: (c["nurse_level"] != "red", c["from"] != "red"))
    return {
        "reports": len(reports),
        "weeks": round(weeks, 1),
        "reviewed": sum(1 for r in reports if r.nurse_level is not None),
        "changes": {k: [v, getattr(proposed, k)] for k, v in baseline.as_dict().items()
                    if k != "version" and getattr(proposed, k) != v},
        "baseline": {"version": baseline.version, **base},
        "proposed": {"version": proposed.version, **prop},
        "transitions": dict(transitions),
        "changed_total": len(changed),
        "changed": changed[:max_changed],
        "safety": {
            "newly_missed_confirmed_red": newly_missed,
            "status": "blocked" if newly_missed else "pass",
            "rule": "The proposal must not stop flagging any report a nurse confirmed as red.",
        },
    }


def to_markdown(result: dict, dataset: str) -> str:
    """A change-impact summary to attach to the change request (see CHANGE_CONTROL.md)."""
    b, p = result["baseline"], result["proposed"]
    pct = lambda v: "–" if v is None else f"{v * 100:.0f}%"
    lines = [
        f"# Triage rule change impact: {b['version']} → {p['version']}",
        "",
        f"Dataset: {dataset}, {result['reports']} reports over {result['weeks']} weeks "
        f"({result['reviewed']} with a nurse grade).",
        "",
        "## Proposed changes",
        "",
        *([f"- `{k}`: {old} → {new}" for k, (old, new) in result["changes"].items()] or ["- None"]),
        "",
        "## Impact",
        "",
        "| Measure | Current | Proposed |",
        "|---|---|---|",
        *[f"| {l.capitalize()} reports | {b['counts'][l]} | {p['counts'][l]} |" for l in ("red", "amber", "green")],
        f"| Red reports per week | {b['red_per_week']} | {p['red_per_week']} |",
        f"| Over-triage (red the nurse downgraded) | {pct(b['over_triage_rate'])} | {pct(p['over_triage_rate'])} |",
        f"| Nurse-confirmed red not flagged red | {b['missed_confirmed_red']} | {p['missed_confirmed_red']} |",
        "",
        f"Reports that change level: {result['changed_total']} "
        f"({', '.join(f'{k} {v}' for k, v in result['transitions'].items()) or 'none'}).",
        "",
        "## Safety gate",
        "",
        f"**{result['safety']['status'].upper()}.** {result['safety']['rule']} "
        f"Newly missed: {result['safety']['newly_missed_confirmed_red']}.",
        "",
        "Sign-off required before release: clinical lead, nursing lead, quality/regulatory.",
    ]
    return "\n".join(lines) + "\n"
