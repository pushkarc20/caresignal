import pytest

from app.triage import InvalidAnswer, Level, TreatmentContext, grade

CHEMO_NADIR = TreatmentContext("chemo", 10)
CHEMO_EARLY = TreatmentContext("chemo", 2)
RT = TreatmentContext("radiotherapy", 20)


@pytest.mark.req("REQ-002", "REQ-007", "REQ-008")
def test_fever_in_nadir_window_is_red_with_reason():
    r = grade({"fever": 38.3}, CHEMO_NADIR)
    assert r.level is Level.RED
    assert "neutropenic" in r.findings[0].reason
    assert r.response_target_minutes == 60


@pytest.mark.req("REQ-003")
def test_fever_during_chemo_outside_nadir_is_still_red():
    assert grade({"fever": 38.0}, CHEMO_EARLY).level is Level.RED


@pytest.mark.req("REQ-003")
def test_same_fever_during_radiotherapy_is_amber():
    assert grade({"fever": 38.3}, RT).level is Level.AMBER


@pytest.mark.parametrize("temp,level", [(36.8, Level.GREEN), (37.5, Level.AMBER), (37.9, Level.AMBER)])
@pytest.mark.req("REQ-004")
def test_temperature_bands(temp, level):
    assert grade({"fever": temp}, RT).level is level


@pytest.mark.parametrize("pain,level", [(0, Level.GREEN), (3, Level.GREEN), (4, Level.AMBER), (6, Level.AMBER), (7, Level.RED)])
@pytest.mark.req("REQ-005")
def test_pain_bands(pain, level):
    assert grade({"pain": pain}, RT).level is level


@pytest.mark.req("REQ-001")
def test_worst_finding_wins_and_is_listed_first():
    r = grade({"fatigue": 0, "diarrhoea": 2, "nausea": 1}, CHEMO_EARLY)
    assert r.level is Level.RED
    assert r.findings[0].symptom == "diarrhoea"
    assert [f.level for f in r.findings] == sorted([f.level for f in r.findings], reverse=True)


@pytest.mark.parametrize("answers", [{}, {"cough": 1}, {"nausea": 3}, {"fever": 50}, {"pain": 11}])
@pytest.mark.req("REQ-006")
def test_invalid_answers_are_rejected(answers):
    with pytest.raises(InvalidAnswer):
        grade(answers, RT)
