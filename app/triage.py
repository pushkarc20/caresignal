"""Rules-based symptom triage engine.

Pure functions, no I/O, so the clinical logic can be read, reviewed and
unit-tested on its own. Rules are simplified from public PRO-CTCAE / CTCAE
style grading and are NOT clinically validated. Do not use for real care.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from enum import IntEnum


class Level(IntEnum):
    GREEN = 0  # self-care advice, reviewed weekly
    AMBER = 1  # nurse reviews the same day
    RED = 2    # nurse calls the patient within the hour

    @property
    def label(self) -> str:
        return {0: "green", 1: "amber", 2: "red"}[self.value]


RESPONSE_TARGET_MINUTES = {Level.RED: 60, Level.AMBER: 8 * 60, Level.GREEN: 7 * 24 * 60}


@dataclass(frozen=True)
class RuleSet:
    """Every clinical threshold the engine uses, in one reviewable, versioned object.

    In a real deployment the clinic's clinicians own these values. A change goes
    through the simulator and clinical sign-off before it is released (see
    docs/regulated/CHANGE_CONTROL.md).
    """
    version: str = "1.0.0"
    fever_threshold_c: float = 38.0        # at or above this is a fever
    borderline_temp_c: float = 37.5        # at or above this is borderline (amber)
    # Days after a chemotherapy cycle starts when white-cell counts are usually
    # lowest (the "nadir"). A fever in this window may be febrile neutropenia.
    nadir_start_day: int = 5
    nadir_end_day: int = 14
    chemo_fever_outside_nadir: str = "red"  # "red" | "amber"
    radiotherapy_fever: str = "amber"       # "red" | "amber"
    pain_amber_from: int = 4
    pain_red_from: int = 7

    def validate(self) -> "RuleSet":
        if not 34.0 <= self.borderline_temp_c <= self.fever_threshold_c <= 41.0:
            raise InvalidRules("Need 34 ≤ borderline ≤ fever threshold ≤ 41 °C")
        if not 1 <= self.nadir_start_day <= self.nadir_end_day <= 28:
            raise InvalidRules("Nadir window must sit within days 1–28, start before end")
        if not 1 <= self.pain_amber_from <= self.pain_red_from <= 10:
            raise InvalidRules("Need 1 ≤ pain amber ≤ pain red ≤ 10")
        for f in ("chemo_fever_outside_nadir", "radiotherapy_fever"):
            if getattr(self, f) not in ("red", "amber"):
                raise InvalidRules(f"{f} must be 'red' or 'amber'")
        return self

    def with_changes(self, **changes) -> "RuleSet":
        unknown = set(changes) - set(asdict(self))
        if unknown:
            raise InvalidRules(f"Unknown rule setting(s): {', '.join(sorted(unknown))}")
        return replace(self, **changes).validate()

    def as_dict(self) -> dict:
        return asdict(self)


class InvalidRules(ValueError):
    pass


DEFAULT_RULES = RuleSet().validate()
NADIR_WINDOW = range(DEFAULT_RULES.nadir_start_day, DEFAULT_RULES.nadir_end_day + 1)


@dataclass(frozen=True)
class Symptom:
    key: str
    title: str
    question: str
    kind: str  # "choice" | "temperature" | "scale"
    options: tuple[str, ...] = ()


SYMPTOMS: tuple[Symptom, ...] = (
    Symptom("fever", "Fever or chills", "What is your temperature in °C?", "temperature"),
    Symptom("nausea", "Nausea or vomiting", "How is your eating and drinking?", "choice",
            ("Queasy, but eating normally", "Eating and drinking less than usual",
             "Cannot keep fluids down for 24 hours")),
    Symptom("diarrhoea", "Diarrhoea", "Stools in the last 24 hours, compared with usual?", "choice",
            ("Up to 3 more than usual", "4 to 6 more than usual", "7 or more, or any blood")),
    Symptom("mouth", "Mouth sores", "How do they affect eating?", "choice",
            ("Sore, but eating normally", "I need soft food", "I cannot eat or drink")),
    Symptom("fatigue", "Tiredness", "How does it affect your day?", "choice",
            ("Tired, but managing", "It limits my daily activities", "I cannot look after myself")),
    Symptom("pain", "Pain", "Rate your worst pain today, 0 to 10", "scale"),
    Symptom("skin", "Skin reaction", "How does the skin look?", "choice",
            ("Pink or dry", "Bright red, itchy or peeling", "Moist, weeping or blistered")),
    Symptom("breath", "Breathlessness", "When do you get breathless?", "choice",
            ("Only with heavy effort", "With light effort, like stairs", "At rest")),
)
BY_KEY = {s.key: s for s in SYMPTOMS}


@dataclass(frozen=True)
class TreatmentContext:
    treatment: str      # "chemo" | "radiotherapy"
    cycle_day: int      # day within the current chemo cycle, or day of RT course


@dataclass(frozen=True)
class Finding:
    symptom: str
    level: Level
    reason: str


@dataclass
class TriageResult:
    level: Level
    findings: list[Finding] = field(default_factory=list)

    @property
    def response_target_minutes(self) -> int:
        return RESPONSE_TARGET_MINUTES[self.level]


class InvalidAnswer(ValueError):
    pass


_NAMED = {"red": Level.RED, "amber": Level.AMBER}


def _grade_temperature(value: float, ctx: TreatmentContext, rules: RuleSet) -> Finding:
    if not 34.0 <= value <= 43.0:
        raise InvalidAnswer(f"Temperature {value} °C is outside 34–43 °C")
    t = f"{value:.1f} °C"
    if value >= rules.fever_threshold_c:
        if ctx.treatment == "chemo" and rules.nadir_start_day <= ctx.cycle_day <= rules.nadir_end_day:
            return Finding("fever", Level.RED,
                           f"Fever {t} on chemo day {ctx.cycle_day}: possible neutropenic fever")
        if ctx.treatment == "chemo":
            return Finding("fever", _NAMED[rules.chemo_fever_outside_nadir],
                           f"Fever {t} during chemotherapy")
        return Finding("fever", _NAMED[rules.radiotherapy_fever], f"Fever {t} during radiotherapy")
    if value >= rules.borderline_temp_c:
        return Finding("fever", Level.AMBER, f"Temperature {t}, borderline: recheck in 1 hour")
    return Finding("fever", Level.GREEN, f"Temperature {t}, normal range")


def _grade_scale(value: float, rules: RuleSet) -> Finding:
    if not 0 <= value <= 10:
        raise InvalidAnswer("Pain must be between 0 and 10")
    v = int(value)
    lvl = (Level.RED if v >= rules.pain_red_from else
           Level.AMBER if v >= rules.pain_amber_from else Level.GREEN)
    word = {Level.RED: "severe", Level.AMBER: "moderate", Level.GREEN: "mild"}[lvl]
    return Finding("pain", lvl, f"Pain {v}/10, {word}")


def grade(answers: dict[str, float | int], ctx: TreatmentContext,
          rules: RuleSet = DEFAULT_RULES) -> TriageResult:
    """Grade a check-in. The overall level is the worst single finding."""
    if not answers:
        raise InvalidAnswer("At least one symptom is required")
    findings: list[Finding] = []
    for key, value in answers.items():
        s = BY_KEY.get(key)
        if s is None:
            raise InvalidAnswer(f"Unknown symptom '{key}'")
        if s.kind == "temperature":
            findings.append(_grade_temperature(float(value), ctx, rules))
        elif s.kind == "scale":
            findings.append(_grade_scale(float(value), rules))
        else:
            idx = int(value)
            if idx not in range(len(s.options)):
                raise InvalidAnswer(f"Answer for '{key}' must be 0–{len(s.options) - 1}")
            findings.append(Finding(key, Level(idx), f"{s.title}: {s.options[idx]}"))
    findings.sort(key=lambda f: f.level, reverse=True)
    return TriageResult(level=max(f.level for f in findings), findings=findings)
