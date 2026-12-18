# CareSignal

A small, working product for **oncology symptom check-in and triage**: a patient on cancer treatment reports symptoms from home, a rules engine grades the report using treatment context, and the nurse queue shows the most urgent reports first, each with the reason it was flagged.

![CareSignal: patient check-in on the left, nurse triage queue on the right, live metrics below](docs/screenshot.png)

I built it as a hands-on way to learn patient-facing digital oncology, the space of electronic patient-reported outcome (ePRO) tools.

> **Demo only.** All patients and reports are fictional. The triage rules are simplified from public PRO-CTCAE / CTCAE-style grading and are **not clinically validated**. Do not use for real care.

## Why this exists

Between clinic visits, patients on chemotherapy or radiotherapy often develop side effects such as fever, diarrhoea or mouth sores. Some wait too long to call, others go straight to the emergency room, and nurses triage unstructured phone calls with no way to tell which one is urgent.

Randomised trials found that weekly symptom self-reporting with nurse alerts improved quality of life, cut emergency visits and lengthened median overall survival from about 26.0 to 31.2 months (Basch et al., *JCO* 2016 and *JAMA* 2017). The hard parts are product problems: getting patients to report, and getting the right report to the right nurse first. CareSignal is a small, end-to-end take on that loop.

## How it works

```mermaid
flowchart LR
    A[Clinic invites patient] --> B[Patient onboarding]
    B --> C[Symptom check-in]
    C --> D{Triage engine<br/>+ treatment context}
    D -->|Red| E[Nurse calls within 1 h]
    D -->|Amber| F[Nurse reviews today]
    D -->|Green| G[Self-care advice,<br/>weekly review]
    E & F & G --> H[Nurse logs action<br/>and can regrade]
    H --> I[Metrics: activation, adherence,<br/>time to red review, over-triage]
```

## What it does

| Who | Can do |
|---|---|
| Patient | Finish a one-minute onboarding, pick symptoms, answer one question per symptom, get clear next steps (call now, nurse reviews today, or self-care) |
| Nurse | Work a queue sorted red, then amber, then green (oldest first within each), see why each report was flagged, log a call or advice, regrade the report, reopen it |
| Clinic lead | See live product metrics: activation, weekly adherence, median time to review red reports, over-triage rate |
| Clinic lead or PM | Propose a change to the triage thresholds and see its impact on past reports before anyone signs it off ([rule-change simulator](#rule-change-simulator)) |

![Live product metrics: activation, weekly adherence, median time to review red reports, over-triage rate](docs/metrics.png)

### Triage logic (`app/triage.py`)

- The overall level is the worst single finding, and every finding carries a plain-language reason.
- **Context matters:** a 38 °C+ fever is **red** during chemotherapy (and is called out as possible neutropenic fever on cycle days 5 to 14), but **amber** during radiotherapy.
- Response targets: red within 1 hour, amber the same day, green reviewed weekly.
- Rules are pure functions with no I/O, so clinicians can review them and tests can pin them down.
- Every threshold lives in one versioned `RuleSet`, and every report records the rule version that graded it.

| Symptom | Green | Amber | Red |
|---|---|---|---|
| Fever | under 37.5 °C | 37.5–37.9 °C, or 38 °C+ on radiotherapy | 38 °C+ on chemotherapy |
| Pain | 0–3 | 4–6 | 7–10 |
| Nausea / vomiting | eating normally | eating less | can't keep fluids down for 24 h |
| Diarrhoea | up to 3 extra stools | 4–6 extra | 7+ or blood |
| Mouth sores | eating normally | needs soft food | can't eat or drink |
| Tiredness | managing | limits activities | can't self-care |
| Skin reaction | pink or dry | bright red, peeling | moist, weeping, blistered |
| Breathlessness | heavy effort | light effort | at rest |

## Rule-change simulator

The thresholds above are clinical content, and changing them is a trade-off: fewer red reports means less nurse workload and less alert fatigue, but a risk of missing a real emergency. The simulator makes that trade-off visible before a change ships.

![Rule-change simulator: a proposal to grade chemo fevers outside the nadir window as amber is blocked because 13 nurse-confirmed red reports would lose their red flag](docs/simulator.png)

1. Change any threshold: fever cut-off, borderline temperature, nadir window, how fevers outside the nadir or during radiotherapy are graded, and pain cut-offs.
2. Past check-ins are re-graded under the rules in force and under the proposal. You see red volume per week, over-triage, and the reports that change level, each with its nurse grade.
3. **Safety gate:** a proposal that stops flagging any report a nurse confirmed as red is **blocked**.
4. **Copy change summary** gives a Markdown impact report to attach to the change request ([change control](docs/regulated/CHANGE_CONTROL.md)).

It replays either the live demo reports or a fictional 90-day history of 600 reviewed reports. That history's nurse grades come from a rule stated in [`app/simulator.py`](app/simulator.py), so the simulator has realistic volume. In a real clinic, nurses' actual regrades would take its place.

What it shows on that history:

| Proposal | Red per week | Over-triage | Gate |
|---|---|---|---|
| Rules in force | 9.7 | 10% | (3 nurse-confirmed reds already graded amber: high fevers on radiotherapy) |
| Chemo fever outside the nadir window → amber | 8.5 | 8% | **Blocked**, 13 confirmed reds lost |
| Fever threshold 38.0 → 38.3 °C | 8.6 | 8% | **Blocked**, 11 confirmed reds lost |
| Fever during radiotherapy → red | 11.2 | 19% | Passes, and closes the 3 misses, but over-triage doubles |

Share a proposal as a link: `http://localhost:8000/#sim=fever_threshold_c:38.3,pain_red_from:8`.

## FHIR in and out

CareSignal can sit on a shared patient record instead of its own seed data.

- **In:** `POST /api/fhir/import` takes a FHIR R4 Bundle with a Patient, an active cancer Condition (ICD-10-CM) and an active chemotherapy or radiotherapy CarePlan (SNOMED CT category, start date = cycle start). It creates or updates the patient. Treatment context comes from the record, and an incomplete record is rejected rather than guessed.
- **Out:** `GET /api/reports/{id}/fhir` returns the report as a **QuestionnaireResponse** (what the patient said, with the triage level and rule version) and a nurse **Task** (priority `stat` for red, the reasons, and the response deadline). Once a nurse logs an action, the Task is `completed`.

[care-journey](https://github.com/pushkarc20/care-journey) uses both against a HAPI FHIR server, with the prior-auth checker and the EOB Explainer reading the same record. The mapping is deliberately small; a production version would follow mCODE.

## Regulated-delivery pack

How CareSignal would be built and changed as a regulated product, with the links checked in CI. See [docs/regulated](docs/regulated/README.md).

- **[Intended use and safety class](docs/regulated/SAFETY_CLASSIFICATION.md):** IEC 62304 Class B (provisional, with the argument for it and what would make it Class C), and my reading of EU MDR Rule 11 and FDA.
- **[Requirements](docs/regulated/requirements.yaml):** 4 user needs and 20 software requirements, each verified by tests marked `@pytest.mark.req("REQ-…")`.
- **[Hazard log](docs/regulated/hazards.yaml):** 7 hazards in the style of ISO 14971, from a missed neutropenic fever to an unreviewed rule change, each with risk before and after its controls.
- **[Traceability matrix](docs/regulated/TRACEABILITY.md):** generated by `scripts/trace.py`. CI fails if a requirement has no test, a hazard has no control, a control isn't verified, or the matrix is stale.
- **[Change control](docs/regulated/CHANGE_CONTROL.md):** how a rule change goes from proposal through the simulator and sign-off to release, with a worked example.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

Open http://localhost:8000. The API docs are at http://localhost:8000/docs. A SQLite file (`caresignal.db`) is created and seeded with five fictional patients on first run; delete it to reset.

With Docker:

```bash
docker build -t caresignal . && docker run -p 8000:8000 caresignal
```

### A two-minute demo

1. Asha K. is on day 10 of a chemo cycle. Check in with **Fever** at 38.4 °C. The report is graded **red** ("possible neutropenic fever") and jumps to the top of the nurse queue.
2. Switch to Ravi M., who is on radiotherapy, and report the same fever. It comes back **amber**, because the same symptom means something different in a different treatment.
3. Pick John D. (marked *new*). He has to finish onboarding before he can report, and the activation metric goes up when he does.
4. In the nurse queue, regrade a red report to amber and log a call. Watch *time to review red* and *over-triage* update.
5. Scroll to the simulator. Set *Chemo fever outside nadir* to amber: red volume drops, but the safety gate blocks it. Set *Fever during radiotherapy* to red instead: it passes, at the cost of more over-triage.

## Test it

```bash
pytest -q
python scripts/trace.py --check   # requirements, hazards and tests still line up
```

Tests cover the triage rules (including the chemo versus radiotherapy fever case and input validation), the configurable rule set, the simulator and its safety gate, and the API flow: onboarding gate, check-in, queue ordering, overdue reports, nurse review, regrading and metrics. Each test names the requirements it verifies.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/symptoms` | Symptom catalogue the patient UI renders from |
| GET | `/api/patients` | Patients with computed cycle day and activation state |
| POST | `/api/patients/{id}/activate` | Complete onboarding |
| POST | `/api/reports` | Submit a check-in; returns the graded report |
| GET | `/api/reports?status=open\|reviewed\|all` | Nurse queue, triage-ordered |
| POST | `/api/reports/{id}/review` | Log an action, optionally regrade |
| POST | `/api/reports/{id}/reopen` | Put a report back in the queue |
| GET | `/api/metrics` | Activation, adherence, time to review red, over-triage |
| GET | `/api/rules` | The triage rule set in force, with its version |
| POST | `/api/simulate` | Re-grade past reports under proposed rules and compare |
| POST | `/api/simulate/report` | The same comparison as a Markdown change summary |
| POST | `/api/fhir/import` | Create or update a patient from a FHIR Bundle |
| GET | `/api/reports/{id}/fhir` | A report as a FHIR QuestionnaireResponse and nurse Task |

## Design decisions

- **Rules before machine learning.** Nurses act on a flag only if they can see why. Transparent rules earn that trust first; trend-based prediction can come later, still with its reasons shown.
- **Worst finding wins.** One severe symptom outweighs several mild ones. There is no averaging.
- **Treatment context comes from the record, not the patient.** Cycle day is computed from the cycle start date. In a real deployment that comes from the oncology information system.
- **Onboarding is a gate.** A patient can't report before they have seen when to call emergency services instead of using the app.
- **Metrics are part of the product.** They are computed from live data at `/api/metrics`, not added on afterwards.
- **Rule changes are design changes.** Thresholds are versioned, simulated against past reports and gated on nurse-confirmed reds, because the cheapest way to cut workload is also the most dangerous.
- **Compliance lives next to the code.** Requirements and hazards are plain YAML in the repo, and CI checks their links to tests, so the traceability can't drift.

## Product notes

- **North star:** first-week activation. The survival benefit shown for symptom monitoring (Basch et al., JAMA 2017) only holds if patients actually report.
- **Guardrail:** over-triage rate. Red is tuned for sensitivity; nurse downgrades are tracked so alert fatigue is visible rather than hidden.
- **Why the oncology record matters:** the rules need regimen and cycle dates. In a real deployment those come from the oncology information system, not from the patient.
- **Next steps:** regimen-specific question sets, caregiver access, local-language and voice check-ins, and trend-based early warnings that always show their reason.

## Limitations

- Not a medical device. The rules have not been clinically validated, and a real version would need clinical sign-off and regulatory review (for example EU MDR or FDA software as a medical device).
- No authentication, roles or audit trail. Anyone who opens the app sees every patient, and the FHIR import endpoint is open.
- Single clinic, single nurse queue, and an English-only interface.
- The simulator's 90-day history and its nurse grades are fictional. Rule approvals are a documented process step, not enforced in the software.
- The regulated-delivery pack shows the method. Its risk ratings are my illustrative judgements, not a validated risk analysis.

## Project layout

```
app/triage.py      rules engine and versioned RuleSet (pure, tested)
app/simulator.py   rule-change simulator and fictional 90-day history (pure, tested)
app/fhir.py        FHIR record in, QuestionnaireResponse and Task out (pure, tested)
app/db.py          SQLite schema and fictional seed data
app/main.py        FastAPI routes, metrics and simulator API
static/            patient app, nurse queue and simulator (plain HTML, CSS, JS)
docs/regulated/    intended use, requirements, hazard log, traceability, change control
scripts/trace.py   builds and checks the traceability matrix
tests/             pytest suite, each test marked with the requirements it verifies
```
