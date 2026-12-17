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

![Live product metrics: activation, weekly adherence, median time to review red reports, over-triage rate](docs/metrics.png)

### Triage logic (`app/triage.py`)

- The overall level is the worst single finding, and every finding carries a plain-language reason.
- **Context matters:** a 38 °C+ fever is **red** during chemotherapy (and is called out as possible neutropenic fever on cycle days 5 to 14), but **amber** during radiotherapy.
- Response targets: red within 1 hour, amber the same day, green reviewed weekly.
- Rules are pure functions with no I/O, so clinicians can review them and tests can pin them down.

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

## Test it

```bash
pytest -q
```

Tests cover the triage rules (including the chemo versus radiotherapy fever case and input validation) and the API flow: onboarding gate, check-in, queue ordering, nurse review, regrading and metrics.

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

## Design decisions

- **Rules before machine learning.** Nurses act on a flag only if they can see why. Transparent rules earn that trust first; trend-based prediction can come later, still with its reasons shown.
- **Worst finding wins.** One severe symptom outweighs several mild ones. There is no averaging.
- **Treatment context comes from the record, not the patient.** Cycle day is computed from the cycle start date. In a real deployment that comes from the oncology information system.
- **Onboarding is a gate.** A patient can't report before they have seen when to call emergency services instead of using the app.
- **Metrics are part of the product.** They are computed from live data at `/api/metrics`, not added on afterwards.

## Product notes

- **North star:** first-week activation. The survival benefit shown for symptom monitoring (Basch et al., JAMA 2017) only holds if patients actually report.
- **Guardrail:** over-triage rate. Red is tuned for sensitivity; nurse downgrades are tracked so alert fatigue is visible rather than hidden.
- **Why the oncology record matters:** the rules need regimen and cycle dates. In a real deployment those come from the oncology information system, not from the patient.
- **Next steps:** regimen-specific question sets, caregiver access, local-language and voice check-ins, and trend-based early warnings that always show their reason.

## Limitations

- Not a medical device. The rules have not been clinically validated, and a real version would need clinical sign-off and regulatory review (for example EU MDR or FDA software as a medical device).
- No authentication, roles or audit trail. Anyone who opens the app sees every patient.
- Single clinic, single nurse queue, and an English-only interface.

## Project layout

```
app/triage.py   rules engine (pure, tested)
app/db.py       SQLite schema and fictional seed data
app/main.py     FastAPI routes and metrics
static/         patient app and nurse queue (plain HTML, CSS, JS)
tests/          pytest suite
```
