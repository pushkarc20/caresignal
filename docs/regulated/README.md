# Regulated-delivery pack

How CareSignal would be built and changed if it were a regulated product. This is portfolio material that shows the working method. It is **not** a regulatory submission, and the risk judgements are illustrative.

| File | What it is | Kept honest by |
|---|---|---|
| [SAFETY_CLASSIFICATION.md](SAFETY_CLASSIFICATION.md) | Intended use, IEC 62304 software safety class, and my reading of EU MDR and FDA classification | Review |
| [requirements.yaml](requirements.yaml) | 4 user needs and 20 software requirements, 15 of them marked as risk controls | `scripts/trace.py` |
| [hazards.yaml](hazards.yaml) | Hazard log in the style of ISO 14971: 7 hazards, each with severity, probability before and after its controls, and residual risk | `scripts/trace.py` |
| [TRACEABILITY.md](TRACEABILITY.md) | Generated matrix: need → requirement → test, hazard → control | CI fails if it is stale or any link is broken |
| [CHANGE_CONTROL.md](CHANGE_CONTROL.md) | How a triage rule change goes from proposal to release, using the rule-change simulator | Rule version stored on every report |

## The checks CI enforces

`python scripts/trace.py --check` fails the build if:

- a requirement has no test marked `@pytest.mark.req("REQ-…")`, or a test points to a requirement that doesn't exist;
- a hazard has no risk control, or uses a requirement that isn't marked as a risk control;
- a requirement marked as a risk control isn't used by any hazard;
- a hazard's residual risk is still in the unacceptable zone;
- `TRACEABILITY.md` doesn't match what the script would generate.

The test job runs in the same workflow, so every requirement in the matrix is verified by a passing test on every push.

## How this maps to tools teams use

In a product team this content would live in a requirements tool such as Jama or Polarion, with Jira for the backlog. Here it's in plain YAML next to the code, so the links are checked by the same CI run as the tests. That's the part tools often leave manual.
