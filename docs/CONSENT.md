# Accounts, consent and access to patient records

**Owner:** Shakil · **Status:** phase 1 of the commercial plan, on `feature/commercial-phase1`. Synthetic data only.

This document describes who can see a patient's record in PharmaLens, how a patient gives and withdraws consent, and what must be true before real patient data is used.

## Who uses PharmaLens

| Account | Where | What they can do |
|---|---|---|
| Patient | Mobile app (a web page stands in until it exists) | Keep a record; approve or decline requests; see who looked; stop access |
| Pharmacy or clinic member | Web | Work inside one organisation, with roles `owner`, `pharmacist`, `staff` or `doctor` |
| Administrator | Web, with an emailed sign-in code | Approve or reject registrations, suspend accounts and organisations, read the full audit log |

- **Organisations** register themselves and stay `pending` until an administrator checks the licence. Pending organisations cannot ask for patient records, but their owner can add the team.
- **Professional registrations** (pharmacist, SLMC doctor) are checked separately, and a registration counts only for its own kind: a verified doctor given the pharmacist role still cannot dispense. A pharmacist or doctor without a verified registration cannot request records or decide on a prescription; they can submit or resubmit one from the Team page. Counter staff need no registration, so staff in a verified pharmacy can request records.
- **Suspension** of an account or an organisation applies to the next request: the account and organisation are re-read on every request, and refresh tokens are revoked.

## How a pharmacy gets consent

1. Staff type the patient's NIC. The NIC is never stored in plain text: a keyed hash finds the record, and an encrypted copy is shown only to the patient.
2. PharmaLens creates a request and, if the NIC belongs to a registered patient, emails them a 6-digit code and (when the app exists) a push notification. The email says which pharmacy is asking, for what and for how long.
3. The patient either approves in the app, choosing to share less if they want, or reads the code to the staff member.
4. The approval creates a **grant**: one organisation, one purpose (`dispense` or `consult`), a scope, and an expiry. The patient can stop it at any time.

The reply to step 1 is the same whether or not the NIC is registered. A request for an unknown NIC looks pending until it expires, and any code entered against it is "not right". The pharmacy's own audit view does not show whether a request matched.

**Limits that stop guessing.** Each code allows 5 attempts and lasts as long as its request, 15 minutes. Wrong codes for one NIC are capped at 10 a day across all organisations, so starting new requests does not give more guesses. Once the cap is reached, codes are refused but requests can still be made and approved in the app, so one pharmacy cannot cut a patient off from others. One organisation can make at most 5 requests a day for one NIC, plus overall caps per member and per organisation.

**Default scopes.** For dispensing, a grant covers allergies and current medicines for 24 hours, at most 72. Doctors can ask for a consultation scope (vitals, history) for up to 90 days.

## Without consent

The review always runs. If the patient is not registered, has no phone, or declines, staff continue without the record. The record is then "unknown", and staff ask the patient about allergies and current medicines. What the patient says is used for that review only. Anything still unknown becomes a "requires review" finding for the pharmacist. The pharmacy never sees a record it was not given.

## The single gate

`project/pharmalens/access.py` is the only code that reads a patient's clinical record. It:

- finds a grant in force for the organisation and purpose, or returns an "unknown" record;
- keeps to the granted scope (for example, no medicines if only allergies were shared);
- writes an audit row for every read (`patient.read`) and every refusal (`patient.read_refused`).

A test fails if any other module calls the unchecked loader.

The record a review used is kept with the prescription as a snapshot, so the pharmacist sees exactly what the rules saw. That snapshot stays visible to the pharmacy on that prescription after the grant ends, because it is part of the dispensing record.

**Writes.** Until profile entries with provenance arrive (phase 2), a pharmacy can only fill in a part of the record that is still unknown. It cannot replace what the record already says, so one pharmacy cannot erase an allergy for everyone. Anything else reported at the counter is used for that review only.

**Administrators** see accounts, organisations and the full audit log, but not clinical records. Opening one needs a written reason of at least 15 characters. It is audited and the patient is emailed.

## Known limits of this phase

- Registration does not prove that the person owns the NIC they enter. A self-registration never attaches an existing record; linking one needs a support process with an identity check.
- The old-to-new NIC conversion (9 digits + V/X to 12 digits) follows the published pattern but has not been checked with the Department for Registration of Persons.
- Licence checks are manual, from uploaded documents. A query against the SLMC or pharmacy registers has not been confirmed.
- The sign-in limit is per account. A per-address limit needs the real client address from the proxy (phase 6).
- Requests leave a small timing difference between registered and unregistered NICs. Email is sent in the background so its delay is not visible.

## Before real patient data

No real patient data may enter PharmaLens until all of these are true:

1. Legal review of obligations under Sri Lanka's Personal Data Protection Act No. 9 of 2022 and health-sector rules. These were named from memory and need confirming with counsel and the regulators.
2. Prescription reading runs on a provider under a data processing agreement with no training on our data, or on a self-hosted model.
3. Clinical sign-off on `data/rules/engine_policy.csv` and the rule files, and a Sri Lankan drug database in place of the 50-drug catalogue.
4. Production keys (`NIC_HASH_KEY`, `DATA_ENCRYPTION_KEY`, `SESSION_SECRET`) are generated, stored outside the repository and backed up. Losing the NIC keys makes every stored NIC unfindable.
5. Backups, a breach procedure and a penetration test.
6. Terms, privacy notice and consent wording are reviewed.
