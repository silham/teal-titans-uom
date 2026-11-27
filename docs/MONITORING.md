# Misuse monitoring

Consent stops casual browsing of patient records, but a member with legitimate access can still misuse it: looking people up by NIC, opening records they do not dispense for, or guessing codes. Monitoring finds these patterns in the audit log and brings them to a PharmaLens administrator.

## How it works

1. **Prevention:** the hard controls are unchanged.
   - Every read goes through the consent gate (`pharmalens/access.py`).
   - Lookups and codes have rate limits.
   - Every query is scoped to an organisation, and the audit log is append-only.
2. **Detection:** fixed rules (`pharmalens/monitoring/rules.py`) count audit metadata: who acted, which action, when, and how many times.
   - They run every `MONITOR_INTERVAL_MINUTES` (default 10) in the API process, and when an administrator presses *Run checks now*.
   - An advisory lock keeps two runs from overlapping.
3. **Pausing:** at a hard threshold, a rule pauses that member's access to patient records, in that organisation only.
   - The member and every administrator are emailed.
   - A pause blocks consent requests, consent codes, scanning a patient's code, opening an e-prescription code, the records pages, a doctor's e-prescription check and signing, and any record read or write in a review.
   - The member can still screen prescriptions without a record, and a paused pharmacist's decisions are still recorded.
   - A pause does not reach work that is already open:
     - A paused member still sees the patient details in reviews a colleague started.
     - They can start a review from an e-prescription a colleague has already opened.
     - When a paused pharmacist approves, the dispensed medicines are still added to the patient's record under that pharmacy's consent.
   - A rule never suspends anyone. Suspension is always an administrator's decision, made from *Accounts* or the organisation list.
4. **Triage:** after the rules finish, an AI step ranks the open alerts and writes a one- or two-sentence summary of each (`pharmalens/monitoring/triage.py`). This is advisory. It runs only after alerts and pauses are stored, it has no tools, and its output changes nothing.
5. **Review:** an administrator reviews each alert under *Admin → Monitoring*, with the audit events behind it, and writes what they found.
   - **Dismiss:** no misuse. A pause the alert started is lifted.
   - **Confirm:** misuse, or still under investigation. A pause stays until it is lifted separately.

After a review, or after a pause is lifted, the rule counts only later events for that subject, so the same events never raise the same alert or pause the member again; new activity can. An alert about an administrator must be reviewed by a different administrator, so a platform with a single administrator cannot close an alert about that administrator.

## The rules

All thresholds are provisional and need confirming with the people who will run the service.

| Rule | Counts | Window | Raises | Pauses at |
|---|---|---|---|---|
| Many NIC lookups not approved | A member's access requests by NIC that were not approved: refused, expired, matching no registered patient (such a request can never be approved), or stopped by the rate limit. It is an absolute count, so instant approvals of patients who already consent cannot hide the rest. | 1 day | 15 | 35 |
| Codes that did not work | Wrong, used or expired consent codes, patient codes and e-prescription codes, and e-prescription attempts stopped by the rate limit | 1 day | 10 | 30 |
| Record reads without consent | Reads refused because no consent was in force | 1 day | 10 | — |
| Records read without a decided review | Patients whose record a pharmacy read to dispense, with no review that reached a pharmacist's decision (approve, override or escalate). A review has 2 hours to reach one. | 7 days | 10 patients, at least half of those read | — |
| One patient read by many organisations | Organisations reading one patient's record | 7 days | 4 | — |
| Record access at night | Record reads and access requests from 22:00 to 06:00 Sri Lanka time. Opening hours are not recorded, so this alert is low severity. | 1 day | 5 | — |
| Administrator opened records | Records an administrator opened with a stated reason | 7 days | 3 | — |

Reads refused because the member is paused are recorded as `patient.read_paused`, and refusals at the API as `access.refused_paused`. No rule counts either, so a paused member's retries do not feed the rules.

The plan also listed how often doctors use break-glass access. Break-glass has not been built yet, so that rule is missing; *Administrator opened records* covers the one existing route into a record without consent.

## What the AI triage sees

Only an allowlist, built in `triage.build_input`:
- the rule code and its description;
- the subject kind: member, organisation, patient or admin;
- the severity, and whether access is paused;
- the counts and ratios;
- the hours counted and the hours since the alert was raised.

Each alert becomes `case-N`, and each subject becomes an alias such as `member-2`, so related alerts can be linked without identifying anyone. It never sees names, emails, NICs, account, organisation or patient ids, notes, or anything from a record. A test checks the payload for every fixture identifier.

The provider is chosen by `MONITOR_TRIAGE_PROVIDER`, separately from the prescription reader:
- `mock` (the default): offline and deterministic.
- `anthropic` or `openai`: uses that provider's model and key from `.env`.
- `off`: no triage.

If the provider fails or returns something unusable, the alerts are left untriaged; nothing else changes.

## Who sees what

- **Administrators** see alerts, pauses and the events behind each alert in the admin console. Every view and review is audited (`admin.alert_viewed`, `admin.alert_dismissed`, `admin.alert_confirmed`, `admin.pause_lifted`, `admin.monitoring_run`).
- **Monitoring's own audit rows** (`monitor.alert_raised`, `monitor.access_paused`) carry no organisation or patient column, so they do not appear in an organisation's audit view or a patient's access history.
- **The paused member** is told by email and sees why their record requests are refused. Their organisation's audit view shows their refused attempts.
- **Patients** are not told about a review, and a read refused because of a pause is not listed in their access history, since nothing was read.

## Known limits

- **Runs in the API process:** every worker runs the loop, and the checks run once per interval across all of them (the last run is recorded in the database). A scheduled job in its own container is not built.
- **Night window:** it is fixed. Organisations' opening hours are not recorded yet.
- **Paused pharmacies and e-prescriptions:** a paused member cannot open an e-prescription code. They can type the lines in from the patient's app instead.
- **Live triage:** it has not been run against a live provider. The offline mock runs end to end in the tests, and the Anthropic and OpenAI adapters are tested with fake clients.
- **Thresholds:** they are not adjustable from the console. Changing them needs a code change.
