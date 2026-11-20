# PharmaLens Workflow

PharmaLens acts as an intelligent **second check** at the final dispensing checkpoint. It investigates risks and explains why pharmacist attention is needed.

## Pharmacist-first workflow

| # | Stage | PharmaLens behavior |
|---|---|---|
| 1 | **Capture** | Staff upload an image or enter a prescription. Vision extracts medication details; a human confirms uncertain text. |
| 2 | **Reconcile** | Normalize brands to active ingredients, strengths, formulations and directions using a verified drug dictionary. |
| 3 | **Contextualize** | Retrieve available allergies, active medicines and relevant patient factors; request missing details. |
| 4 | **Screen** | Use structured clinical rules/reference data to flag interactions, allergies, duplications and selected contraindications. |
| 5 | **Review** | Prioritize issues, cite evidence, propose clarifying questions and record the pharmacist's decision. |

```
Prescription (image / text)
        │
        ▼
  1. Capture ──► human confirms uncertain text
        │
        ▼
  2. Reconcile ──► brand → ingredient, strength, form
        │
        ▼
  3. Contextualize ──► allergies, current meds, missing info
        │
        ▼
  4. Screen ──► deterministic safety rules + evidence
        │
        ▼
  5. Review ──► pharmacist decision + audit trail
```

## Multi-agent architecture

| Agent | Responsibility |
|---|---|
| **Prescription Understanding** | Reads and structures the prescription; flags uncertainty in names, units or dosage. |
| **Medication Identity** | Resolves brand names to verified ingredients and drug identifiers. |
| **Patient Context** | Checks documented allergies/medication history and identifies missing information. |
| **Clinical Evidence** | Retrieves and cites approved warnings; runs deterministic interaction and safety checks. |
| **Review Orchestrator** | Coordinates agents, consolidates findings and prepares human-readable pharmacist actions. |

## What makes it agentic?

Rather than returning a drug-pair lookup, the orchestrator selects tools, requests missing context, resolves uncertainty, verifies evidence and assembles a traceable investigation.

**The clinical safety rules — not the language model — determine which documented risks are triggered.**

## Illustrative demo

A simulated patient with a recorded **penicillin allergy** presents a prescription including **amoxicillin**. PharmaLens:

1. extracts the medicine from the prescription,
2. confirms the active ingredient,
3. detects the recorded allergy conflict,
4. surfaces the supporting evidence, and
5. routes the case to pharmacist review.

No medicine is dispensed or changed by AI.
