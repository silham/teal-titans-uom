# PharmaLens Workflow

PharmaLens is a **second check** at the final dispensing checkpoint. It investigates the risks in a prescription and explains why the pharmacist's attention is needed. It never dispenses, substitutes or approves a medicine.

**Status (29 November 2026):** all five stages are built and running on the [hosted site](https://pharmalens.silham.dev). Screening covers allergies, interactions, conditions, dose limits, duplicates and missing context. See [ARCHITECTURE.md](ARCHITECTURE.md) for how it is built.

## Pharmacist-first workflow

| # | Stage | What PharmaLens does |
|---|---|---|
| 1 | **Capture** | Staff upload a photo, send one from a paired phone, type the lines or enter a patient's e-prescription code. A vision model reads images, and a person confirms uncertain text. |
| 2 | **Reconcile** | Matches each name as written to the verified catalogue: brand to active ingredient(s), strength, form and directions. |
| 3 | **Contextualize** | Reads the patient's allergies, current medicines and conditions under the patient's consent, and asks for what is missing. |
| 4 | **Screen** | Applies deterministic clinical rules for allergies, interactions, conditions, dose limits, duplicate ingredients and missing context. |
| 5 | **Review** | Ranks the findings, cites the evidence for each, and records the pharmacist's decision in the audit trail. |

```
Prescription: photo · phone scan · typed lines · e-prescription code
        │
        ▼
  1. Capture ──► review triggers flag uncertain fields
        │
        ▼
  2. Reconcile ──► brand → ingredient, strength, form
        │
        ▼
  3. Contextualize ──► allergies, current medicines, conditions (consent gate)
        │
        ▼
     ⏸ Pause 1: staff confirm flagged fields and supply missing context
        │            (skipped when nothing is uncertain)
        ▼
  4. Screen ──► deterministic rules + evidence
        │
        ▼
     ⏸ Pause 2: pharmacist approves, overrides with reasons, or escalates
        │
        ▼
  5. Record ──► dispensing record, patient's current medicines, outcome to the prescriber, audit trail
```

## The five agents

| Agent | Stage | Responsibility | Uses a model? |
|---|---|---|---|
| **Prescription Understanding** | 1 | Reads the image into structured lines with a box for each line on the image. Review triggers then flag uncertain names, units or doses. | Yes, for reading the image only |
| **Medication Identity** | 2 | Resolves names to catalogue products: exact match, then similar spelling (flagged as look-alike), else unresolved | No |
| **Patient Context** | 3 | Reads the record through the consent gate and identifies missing or unshared information | No |
| **Clinical Evidence** | 4 | Runs the safety rules and attaches each finding's rule, source, prescription line and record entry | No |
| **Review Orchestrator** | 5 | Routes between steps, pauses for people, enforces the decision rules and records the outcome | No |

Every agent step is shown to the pharmacist under "How this review was produced", with the tool it used.

## What makes it agentic?

The workflow does not just look up drug pairs. It routes on what it finds:

- It **skips the confirmation pause** when nothing is uncertain, and stops for staff when something is.
- It **asks for missing context**, such as allergies or current medicines, when the record lacks them or the patient has not shared them.
- It **asks once more** when a corrected name still cannot be identified, and then stops instead of guessing.
- It **turns anything still unknown into a "requires review" finding**, so missing information is never read as "no risk".
- It **verifies evidence** by linking every finding to its rule, its source and the exact place on the prescription.

**The clinical safety rules, not the language model, decide which documented risks are triggered.** A model can add a review flag but can never remove one. The same confirmed input always gives the same findings.

## Human decisions

**Pause 1: staff confirmation.** Each extracted field is shown next to the text as written. When the prescription came from an image, the drug name and strength are always highlighted. Highlighted fields must be confirmed or corrected before screening, and each correction is audited.

**Pause 2: pharmacist decision.** Only a pharmacist can decide:

| Action | Allowed when | Result |
|---|---|---|
| Approve | No major or contraindicated alert is open | Approved |
| Override | Every major or contraindicated alert has its own reason | Approved with override |
| Escalate | Always | Referred back to the prescriber |

After an approval, a dispensing record is kept. Where the patient's consent covers current medicines, the dispensed medicines are added to their record. An e-prescription is filled once, and the outcome goes back to the doctor who wrote it.

## Examples

**Allergy conflict.** A synthetic patient with a recorded **penicillin allergy** brings a prescription for **Amoxil 500 mg**. PharmaLens:

1. reads the line from the photo and asks staff to confirm the medicine and strength,
2. resolves Amoxil to amoxicillin, a penicillin,
3. finds the recorded penicillin allergy in the shared record,
4. raises a **major** allergy alert citing the rule, its source, the prescription line and the record entry, and
5. blocks approval until the pharmacist gives a reason or escalates.

**Several risks at once.** A patient with a recorded **pregnancy** is prescribed **warfarin** with **ibuprofen 800 mg four times a day**. PharmaLens raises, in order of severity:

- warfarin is **contraindicated** in pregnancy,
- ibuprofen in pregnancy is a **major** caution (NSAIDs can harm the fetus),
- warfarin with ibuprofen is a **major** interaction (bleeding risk), and
- the daily ibuprofen dose of 3200 mg is above the limit (**major**).

No medicine is dispensed or changed by AI.
