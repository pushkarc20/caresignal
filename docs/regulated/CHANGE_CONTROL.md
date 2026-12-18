# Triage rule change control

The thresholds that decide red, amber and green are clinical content. They belong to the clinic's clinicians, and changing them is a design change. This is the path a change takes.

```
Proposal → Simulate → Review → Sign-off → Release → Monitor
```

| Step | Who | What happens | Evidence |
|---|---|---|---|
| 1. Proposal | Clinical lead or product manager | States the change and why, for example "too many low fevers outside the nadir are called as urgent" | Change request (in a real team, a Jira or Jama item) |
| 2. Simulate | Product manager | Runs the proposal in the rule-change simulator over past reports. A proposal that stops flagging any nurse-confirmed red report is **blocked** and has to argue that explicitly | The Markdown change summary from **Copy change summary** or `POST /api/simulate/report` |
| 3. Review | Clinical lead, nursing lead | Read the changed reports one by one, not only the totals | Review notes on the change request |
| 4. Sign-off | Clinical lead, nursing lead, quality/regulatory | Approve, or send back | Signatures on the change request |
| 5. Release | Engineering | New `RuleSet` values and a new `version` in `app/triage.py`. Tests for the new behaviour, each marked with its requirement. `scripts/trace.py` regenerated | Pull request; CI green, including the traceability check |
| 6. Monitor | Product manager, nursing lead | Watch over-triage and time to review red for four weeks, by rule version | Metrics panel; the `rules_version` stored on every report |

## Worked example

Nurses say low fevers outside the nadir window cause too many urgent calls. A proposal sets `chemo_fever_outside_nadir` to amber.

In the simulator, over 600 fictional reports from 90 days, red reports drop from 9.7 to 8.5 a week, and over-triage drops from 10% to 8%. But **13 reports that nurses confirmed as red would no longer be flagged**, mostly fevers of 38.5 °C or more. The safety gate blocks the change.

The better proposal is a narrower one: keep red for higher fevers outside the nadir, which needs a new rule setting. That's a new requirement, with its own test and its own simulation, before anyone signs.

The simulator also shows a gap in the rules in force: 3 nurse-confirmed red reports are graded amber today, all high fevers during radiotherapy. Setting `radiotherapy_fever` to red closes that gap and passes the gate, but over-triage roughly doubles, from 10% to 19%. That trade-off is a clinical call, and the change summary gives the reviewers the numbers to make it.

## What is not built

Approvals and signatures are a process step here, not a feature. A production version would record approvals in the system and refuse to activate an unapproved rule version.
