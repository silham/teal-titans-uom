# Accounts, consent and access to patient records

**Owner:** Shakil · **Status:** phases 1 to 3b of the commercial plan. Synthetic data only.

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

**Instead of the NIC**, the patient can show a one-time code from the app ("Show my code"), and the pharmacy scans it with a paired scanner phone. The code lasts 5 minutes and works once; only its hash is stored. Scanning it starts the same request as typing the NIC, with the same limits and the same answer from the patient. It never grants access by itself: a code photographed by someone else only produces a request the patient can decline. The phone is never told who the patient is.

**Scanner phones** can send photos and codes, and nothing else: their tokens are refused by every endpoint that reads prescriptions or records (see [MOBILE.md](MOBILE.md)).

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

## The record is a list of entries

Each allergy, current medicine, condition and measurement is an entry that says who added it: the patient, a doctor, a pharmacy, or the earlier record (`import`). Entries are never deleted and their content never changes; the database refuses both. An entry can be **ended** (no longer true, with who ended it and why), **marked as entered in error** by the person who added it, or **disputed** by the patient.

"Not known" and "none" stay different: "none" is its own entry ("no known allergies", "takes no medicines"). An allergy or open-ended medicine added later ends it. Removing the last allergy or medicine does not bring "none" back: the record returns to "not known" until someone states "none" again, so the next review asks.

| Who | May add | May end |
|---|---|---|
| Patient | Anything, to their own record | Their own entries; any medicine ("no longer taking"). Others' allergies and conditions they dispute instead |
| Pharmacy, with dispensing consent covering that part | Allergies and current medicines | Nothing |
| Doctor, with consultation consent covering that part and a verified registration | Anything in scope | Any entry in scope, with a clinical reason |

**Nothing a pharmacy does can reduce what screening sees.** At the counter, what the patient says is merged with the record for that review: a recorded allergy the patient does not mention still counts. New items are added to the record (with consent), and nothing is removed. A disputed entry still counts until a doctor ends it. The plan called these "proposals"; they take effect at once instead, because an addition only adds caution, and the patient sees each one and can dispute it.

A record never takes an entry it already lists (same substance, medicine and strength, or condition).

**Dispensing.** When a pharmacist approves (with or without an override), a dispensing record is kept for the pharmacy, even for an unidentified patient. With dispensing consent covering current medicines still in force at the decision, each line is also added to the patient's current medicines until the course ends: the stated duration, or 30 days (`DISPENSED_MEDICINE_DAYS`) when none is given. Dispensing the same product again replaces the earlier course. An escalated prescription is not dispensed.

**What others see of an entry.** A pharmacy or clinic sees what kind of source added an entry ("a pharmacy", "a doctor", "the patient", "your pharmacy"), never which other organisation or person, as that would reveal where else the patient goes. The patient sees every name.

**Telling the patient.** When someone else adds or ends an entry, the patient is emailed who did it and how many items, never what they are. The details are in the app.

## Pharmacies and clinics reading a record

`/api/records` lists only the patients who have given this organisation consent that is still in force; there is no search. Opening a record is a live read through the gate: audited, limited to the granted scope, and refused (with the same reply whether or not the patient exists) without consent. A pharmacy reads for dispensing; a clinic's doctors read for consultation and need a verified registration.

**Administrators** see accounts, organisations and the full audit log, but not clinical records. Opening one needs a written reason of at least 15 characters. It is audited and the patient is emailed.

## Known limits of this phase

- Registration does not prove that the person owns the NIC they enter. A self-registration never attaches an existing record; linking one needs a support process with an identity check.
- The old-to-new NIC conversion (9 digits + V/X to 12 digits) follows the published pattern but has not been checked with the Department for Registration of Persons.
- Licence checks are manual, from uploaded documents. A query against the SLMC or pharmacy registers has not been confirmed.
- The sign-in limit is per account. A per-address limit needs the real client address from the proxy (phase 6).
- Requests leave a small timing difference between registered and unregistered NICs. Email is sent in the background so its delay is not visible.
- Conditions are recorded and shown but not yet used by the screening rules.
- A dispensed course ends by date only; refills and courses taken "as needed" use the 30-day default.

## Before real patient data

No real patient data may enter PharmaLens until all of these are true:

1. Legal review of obligations under Sri Lanka's Personal Data Protection Act No. 9 of 2022 and health-sector rules. These were named from memory and need confirming with counsel and the regulators.
2. Prescription reading runs on a provider under a data processing agreement with no training on our data, or on a self-hosted model.
3. Clinical sign-off on `data/rules/engine_policy.csv` and the rule files, and a Sri Lankan drug database in place of the 50-drug catalogue.
4. Production keys (`NIC_HASH_KEY`, `DATA_ENCRYPTION_KEY`, `SESSION_SECRET`) are generated, stored outside the repository and backed up. Losing the NIC keys makes every stored NIC unfindable.
5. Backups, a breach procedure and a penetration test.
6. Terms, privacy notice and consent wording are reviewed.
7. Counsel confirms how an append-only record (entries are never deleted) meets the right to erasure and correction under the PDPA, and how long dispensing records must be kept.
