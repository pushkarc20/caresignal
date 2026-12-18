# Intended use and safety classification

> My reading for a portfolio project, not regulatory advice. A real product would need a regulatory affairs review.

## Intended use

CareSignal lets adult patients on chemotherapy or radiotherapy report symptoms between visits. It sorts the reports by urgency using thresholds the clinic sets in advance, so that oncology nurses see the most urgent first.

- **It does not diagnose** and does not recommend treatment. A nurse reviews every report and makes every clinical decision.
- **It is not an emergency service.** Onboarding tells patients to call emergency services for emergencies (REQ-012).
- **Users:** patients and caregivers at home; oncology nurses at the clinic.

## IEC 62304 software safety class: B (provisional)

IEC 62304 classes software by the worst harm a software failure could contribute to, after risk controls outside the software:

| Class | Worst harm |
|---|---|
| A | No injury possible |
| B | Non-serious injury possible |
| C | Death or serious injury possible |

The worst failure is HAZ-01: a fever during the chemotherapy nadir that is not flagged red. Without outside controls that could lead to death, which would mean **Class C**.

I classify it **B, provisionally**, because of risk controls that sit outside the software:

1. Patients keep their existing "call us if your temperature is over 38 °C" instructions and emergency numbers. The app adds a channel; it doesn't replace one.
2. A nurse reviews every report within its response target.

That argument needs the clinic's protocol to back it. If a reviewer doesn't accept these as independent controls, the software is Class C, and the main extra cost is more rigorous unit-level verification and documentation of the triage engine. The engine is kept in one pure module (`app/triage.py`) partly so that this would be cheap.

## Medical device classification (my reading)

- **EU MDR, Rule 11.** Software that provides information used to make decisions for diagnostic or therapeutic purposes is at least Class IIa. It is IIb where those decisions could cause a serious deterioration of health. Triage that decides who is called first for a possible neutropenic fever probably lands in **IIa or IIb**.
- **US FDA.** It alerts clinicians to time-critical findings and shows patients a next step, so it would likely not qualify as non-device clinical decision support. It would be regulated as device software.

## What this means for the product

- Every rule change is a design change: it follows [CHANGE_CONTROL.md](CHANGE_CONTROL.md).
- Every report records the rule version that graded it (REQ-014), so any past grade can be explained.
- Requirements, hazards and tests stay traceable in CI ([TRACEABILITY.md](TRACEABILITY.md)).
