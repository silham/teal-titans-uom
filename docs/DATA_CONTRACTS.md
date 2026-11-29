# PharmaLens Data Contracts

**Owner:** Shakil · **Status:** v0.1, matches the code. The Pydantic models in `project/pharmalens/contracts/` are the source of truth; this page explains them and lists what each teammate's files need to look like.

## 1. Extraction output (Ashfak → pipeline)

Follows [extraction_schema.md](research/extraction_schema.md). Every field has the same shape:

```json
{ "value": "500 mg", "raw_text": "500mg", "confidence": "high", "needs_review": true, "review_reasons": ["always_confirm_strength"] }
```

One medication line: `line_no`, `drug_name`, `strength`, `form`, `dose`, `frequency`, `duration`, `route`, `as_needed`, plus three additions:

| Added | Why |
|---|---|
| `timing` | The glossary normalises `AC`/`PC` and time of day; the draft schema had nowhere to put them. |
| `quantity` | For `Disp.` quantities. |
| `bbox` | `[x1, y1, x2, y2]` in pixels of the stored image, one box per line. Lets an alert show the region of the prescription it refers to. |

Rules:
- `raw_text` is never dropped, including after a human corrects the value.
- **`drug_name.value` is the name as written** ("Amoxil"), not the ingredient. Mapping to an ingredient is Medication Identity's job. The example in extraction_schema.md §1 shows `"value": "Amoxicillin"` for `"raw_text": "Amoxil"`, which contradicts its own note; proposed fix: make the example value "Amoxil".
- `needs_review` is final only after the review triggers run ([ARCHITECTURE.md](ARCHITECTURE.md) §6).

**Labels file** (`data/prescriptions/labels.json`), the shape the loader and evaluation read:

```json
{ "prescriptions": [ {
    "prescription_id": "rx_001", "image": "rx_001.jpg", "image_type": "printed | handwritten | poor_photo",
    "prescriber": "Dr. A. Perera", "date": "2026-11-20",
    "items": [ { "line_no": 1, "drug_name": "Amoxil", "strength": "500 mg", "form": "capsule",
                 "dose": "1", "frequency": "TDS", "duration": "5 days" } ] } ] }
```

Label values are the normalised values. Frequency, strength and duration are compared by meaning, so `TDS` and `3/day` both count as correct.

## 2. Reconciled medication (Medication Identity)

`item_id` (`rx:<line>` or `active:<n>`), `origin` (`new` / `active`), `name_as_read`, `catalogue_id`, `subject` (the catalogue `active_ingredients` text), `ingredients[]`, `rxcui`, `match` (`exact` / `fuzzy` / `unresolved`), `candidates[]`, `strength_components[]`, `directions`.

`directions` is derived from the confirmed text: `dose_amount`, `dose_unit`, `per_day`, `interval_h`, `time_of_day[]`, `with_food`, `as_needed`, `duration_days`, `quantity`. A frequency that cannot be parsed stays unknown; it is never guessed.

## 3. Patient context (Gishani → pipeline)

`data/patients.json`:

```json
{ "patients": [ {
    "patient_id": "pt_001", "name": "…", "age": 54, "sex": "M",
    "allergies": [ { "substance": "Penicillin", "reaction": "rash" } ],
    "active_medications": [ { "name": "Warfarin", "strength": "5 mg", "dose": "1", "frequency": "OD" } ] } ] }
```

**`null` means "not known"; `[]` means "none recorded".** The difference matters: `null` produces a missing-context finding, `[]` does not. An allergy `substance` may be a class ("Penicillin", "NSAIDs", "Sulfa"), an ingredient or a brand; `allergy_class` can optionally name the class key directly.

`PatientContext` also has optional `weight_kg`, `height_cm` and `blood_type`, filled only when a consent scope includes vitals. The pipeline only ever receives a context built by `pharmalens.access`. A part of the record outside the granted scope arrives as `null` ("not known"), exactly like a gap in the record. `conditions` (a list of `{name, note}`) is filled only with the `history` scope and is not yet used by the rules. In the database the record is a list of append-only entries (`profile_entries`: kind, body, source, origin, status), and `pharmalens.access` builds the context from the current ones. The prescription keeps the context it used as `patient_snapshot`, with three extra keys: `access` (`granted`, `no_consent`, `unidentified`, or `paused` when the member's access to records is paused by [monitoring](MONITORING.md)), `scope`, and `entries` (the current entries in scope, showing the kind of source only). An approved prescription also has a dispensing record (`dispense_records`: the lines given out and whether they were added to the patient's record). See [CONSENT.md](CONSENT.md).

At start-up, each synthetic patient gets a made-up 12-digit NIC derived from its `patient_id` (`pharmalens.store.seed.demo_nic`).

## 4. Finding (Clinical Evidence → dashboard)

| Field | Meaning |
|---|---|
| `type` / `types[]` | `allergy`, `contraindication`, `interaction`, `dose`, `duplicate`, `missing_context`. `types` has more than one entry after a merge. |
| `disposition` | `alert` or `requires_review` |
| `severity` | `contraindicated`, `major`, `moderate`, or null for requires-review |
| `rule_refs[]` | IDs that exist in `data/rules/`: `I0xx`, `DUP0xx`, `CD0xx`, `DL0xx`, an allergy class name, or a policy ID |
| `subjects[]` | The catalogue `active_ingredients` text of each medicine involved |
| `what`, `why`, `action` | Shown in that fixed order |
| `sources[]` | Copied from the rule's `source` column |
| `evidence[]` | The rule, the prescription line (with `raw_text` and `bbox`) and the patient record entry |
| `uncertainty[]` | What could not be established |
| `kb_version` | Hash of the reference files used, together with the approved knowledge-base entries if there are any |

**Outcome** is derived from the findings and never read from rule text: `alert` if any finding is an alert, else `requires_review` if there is any finding, else `no_alert`.

## 5. Test case and audit event

Test cases use exactly the shape in [evaluation_plan.md](research/evaluation_plan.md) §2, in `data/test_cases.json` as `{ "test_cases": [...] }`. Two conventions:
- `subjects` are catalogue `active_ingredients` strings, for example `"Sulfamethoxazole + Trimethoprim"`.
- A `missing_context` finding uses the policy ID as `rule_ref` (`MC001`–`MC004`) and these subjects: `allergy_status`, `active_medications`, or the name as written.

An expected finding is matched by a system finding with the same subjects whose `types` include the expected type. A merged finding can satisfy two expected findings.

Audit event: `at`, `actor_id`, `actor_role`, `action`, `prescription_id`, `organisation_id`, `patient_id`, `consent_grant_id`, `entity`, `before`, `after`, `reason_code`, `note`, `kb_version`. The table rejects updates and deletes. `actor_id` is an account id (the demo accounts' ids are `staff`, `pharmacist`, `doctor`, `admin` and `patient`). An organisation's own audit view drops `patient_id` and the match details from consent rows, and `patient_id` from e-prescription (`erx.*`) rows.

**E-prescription** (table `e_prescriptions`, migration 007). A signed line is the typed line (`drug_name`, `strength`, `form`, `dose`, `frequency`, `duration`, `as_needed`), plus `line_no`, the `catalogue_id` it resolved to and its `ingredients`. The row also holds the signer (`doctor_id`, `doctor_name`, `licence_number`), the clinic, the patient, the consultation grant, the `screening` result (a `ScreeningResult`, §4) and `acknowledgements` (`finding_id`, `reason`). It is sealed by `content_hash` (sha256 of the canonical JSON of the signed fields) and `seal` (HMAC of that hash with `ERX_SIGNING_KEY`). `state` is computed: `issued`, `filled`, `cancelled` or `expired`.

Each side gets a different view of it: the clinic everything, the pharmacy the paper-prescription view, the patient `PatientEPrescription` in `docs/openapi.json`. An outcome reported to the doctor is `action`, `note`, the pharmacy, the pharmacist and the time, plus per finding `type`, `disposition`, `severity`, `resolution` and `reason_code`.

## 6. How the reference data is read, and what was added

No existing row in `drug_catalogue.csv`, `interactions.csv`, `allergy_classes.csv` or `duplicates.csv` was changed. One file was added: **`data/rules/engine_policy.csv`**. Every row has a `source` and `status = provisional`.

> **For Shazan and the clinical advisor:** the values in `engine_policy.csv` were chosen by engineering so the engine could run. They are placeholders until you confirm or change them. Changing a value needs no code change.

| Gap in the data | Resolution | Where |
|---|---|---|
| Combination products are matched as whole strings in some rules but need splitting in others | `active_ingredients` is split on ` + ` into a set. A rule side or allergy trigger matches a product that contains all of its ingredients. "Codeine + Paracetamol" in the opioid class therefore does not match plain paracetamol. | Loader |
| Duplicate-rule membership exists only as text | The `D0xx` IDs in `example_products` are the members. Unknown IDs stop the load. For single-ingredient rules the IDs must equal the catalogue products containing that ingredient. | Loader |
| Allergy and duplicate rules have no severity | Policy rows `ALGP01–08` and `DUPP01–07`. Provisional: class trigger major, cross-reactive moderate; DUP002/003/004/006 major, DUP001/005/007 moderate. | `engine_policy.csv` |
| `DUP004` and `I012` both fire on enalapril + losartan | Interaction and duplicate alerts on the same pair merge into one finding citing both rules. The more severe leads. | Code |
| "Route to review" wording | Penicillin allergy + cephalosporin: moderate alert. Any opioid allergy: requires review, no severity. Sulfonamide-antibiotic allergy + furosemide, thiazide or sulfonylurea: no finding. | `engine_policy.csv` |
| One catalogue strength per ingredient | A different strength is normal. Only a tenfold or larger difference is flagged (`strength_not_available`). | Code |
| `DUP001` needs dose arithmetic | Two paracetamol products are always a finding. If strength × dose × frequency can be computed for all of them and the total reaches 4000 mg/day (`LIM001`), severity becomes major. If not computable, the finding says so. | Code + policy |
| `DUP003` lists aspirin 75 mg as "analgesic dose" | Aspirin counts as an NSAID duplicate only at or above `LIM002` (provisionally 150 mg). Unstated strength counts, with an uncertainty note. | `engine_policy.csv` |
| M2 is defined two ways | Both are reported: silent errors over all fields (M2a) and over wrong fields (M2b). | Evaluation |

Derived rules, also in `engine_policy.csv`:

| ID | Fires when | Result |
|---|---|---|
| `DUP900` | Two lines share an ingredient and no `DUP0xx` rule covers the pair | Major alert |
| `DUP901` | A prescribed product is the same catalogue product as a current medicine | Requires review ("continuation or duplicate?") |
| `ALG900` | Recorded allergy to a catalogue ingredient outside every class, and it is prescribed | Major alert |
| `MC001` / `MC002` | Allergy status / current medicines not known | Requires review |
| `MC003` | A medicine is not in the catalogue, or matched by similar spelling only | Requires review (a similar-spelling match is still screened) |
| `MC004` | A recorded allergy matches no class or ingredient | Requires review |

Two more engine rules:
- A finding needs at least one newly prescribed medicine. Two medicines the patient already takes are not re-alerted, and allergies are checked against new lines only.
- Duplicate rules count medication lines, so two brands of the same catalogue product (Brufen + Nurofen) are a duplicate.

### Conditions, contraindications and dose limits

Three files hold these rules. Every row has a `source` and `status = provisional`: they were drafted by engineering and need clinical sign-off. A bad row (unknown ingredient, class or severity, an alert with no severity, a repeated ID) stops the load.

| File | Columns | Read as |
|---|---|---|
| `condition_classes.csv` | `condition_class, label, aliases, age_below, source, status` | A class is a group of conditions. `aliases` (`;`-separated) are the spellings staff and patients use; a spelling may stand for one class only. `age_below` makes an age band instead: the class applies to anyone younger than it, from the recorded age. |
| `contraindications.csv` | `rule_id, condition_class, drug, severity, disposition, risk, recommended_action, source, status` | `drug` is one or more ingredient sides (`;`-separated, combinations with ` + `), written like the sides of `interactions.csv`. `disposition` is `alert` (with a `severity`) or `requires_review` (no severity, used when a value such as eGFR is needed). IDs are `CD0xx`; `CI0xx` belongs to approved community interactions. |
| `dose_limits.csv` | `limit_id, ingredient, form, max_single_mg, max_daily_mg, min_age, source, status` | Adult limits for one ingredient. Either maximum may be empty. `form` limits the row to one catalogue form (for example `inhaler`). `min_age` is the age the adult limit applies from. |

How they are used:
- A contraindication finding needs a newly prescribed medicine and an active class, from a recorded condition or from the age. Current medicines are not checked.
- The day's total for a dose limit adds the new line and the patient's current medicines that contain the ingredient. A total strictly above the limit is a major alert. When `DUP001` reports combined paracetamol as reaching its maximum (`LIM001`), the dose rule does not report the total again; otherwise it checks it.
- A dose written as a mass ("400 mg", "1 g", "100 mcg") is that amount. It is not multiplied by the strength. A mass mixed with anything else ("2 x 500 mg", "15 mg/kg"), or given for a combined product, cannot be worked out (`DOSE900`).
- The app reads a patient with no condition entries as "conditions not known" (`MC005`), including a synthetic patient whose file says `[]`. The screening evaluation reads the file directly, where `[]` means none recorded.
- A line with no directions at all is not reported by the dose rules: the prescription reader already sends it back for confirmation. Directions that are given but cannot be turned into a daily amount (for example "as needed" with no frequency) are `DOSE900`.

| ID | Fires when | Result |
|---|---|---|
| `MC005` | The patient's conditions (or age) are not available, and a new medicine has a major or contraindicated rule for a condition (or age band) | Requires review |
| `MC006` | A recorded condition matches no class, and a new medicine has such a rule | Requires review |
| `DOSE01` / `DOSE02` | A single dose / the estimated day's total is above the adult maximum | Major alert |
| `DOSE900` | Directions are given but the daily amount cannot be worked out | Requires review |
| `DOSE901` | The patient is younger than `min_age`, or the product is for children and the age is not recorded | Requires review |

`data/abbreviations.json` is the machine-readable form of [abbreviations.md](research/abbreviations.md). A test fails if a token in the markdown is missing from the JSON.

**Approved entries** (migration 010, [KNOWLEDGE.md](KNOWLEDGE.md)) are layered over these files and never written to them. Each row of `kb_entries` adds, replaces or retires one medicine, allergy class or interaction by key; its `body` has the shape of the models in `project/pharmalens/knowledge/models.py`, and the same loader checks apply. An allergy class entry carries its own severities, which become provisional policy rows `ALGC-<class>-T` and `-X`. A finding resting on an entry cites it in `sources[]`.

## 7. Open questions for the team

1. **Shazan / advisor:** confirm or change every row of `engine_policy.csv`, in particular the 150 mg aspirin cut-off and the severities.
2. **Shazan:** `allergy_classes.csv` penicillin row ends its `recommended_action` with "this is the penicillin-allergy -> amoxicillin demo case", which is shown to the pharmacist as advice. Consider moving that note elsewhere.
3. **Shazan / advisor:** when a prescribed product is the *same* product as a current medicine, the engine raises only `DUP901` (requires review) and does not apply the 4 g/day paracetamol check. A patient already on paracetamol 4 g/day who is prescribed more Panadol therefore gets "requires review", while Panadeine in the same situation is a major alert. Should the daily-maximum check also apply here?
4. **Ashfak:** agree the three added extraction fields, the `drug_name.value` rule and the labels shape above.
5. **Gishani:** agree the test-case conventions in §5. The fixtures under `data/fixtures/` follow them and can be used as a template.
6. **All:** the real files replace the fixtures automatically once they exist at `data/patients.json`, `data/test_cases.json` and `data/prescriptions/labels.json`.
