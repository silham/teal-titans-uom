# PharmaLens: Team Plan for Planning, Research & Data Gathering

**Team:** Teal Titans · **Phase:** Foundation (see [PROJECT_DETAILS.md §4](PROJECT_DETAILS.md#4-hackathon-delivery-plan))

This document splits the initial planning, research and data-gathering work among the four team members. Each person owns one workstream that maps to a part of the [PharmaLens workflow](Workflow.md). Each workstream lists the research questions to answer, the data to gather, and the files to deliver.

## Overview

| Member | Workstream | Workflow stage / agent |
|---|---|---|
| **Shakil** | Project lead, architecture & agent orchestration | Review Orchestrator · backend · repo |
| **Ashfak** | Prescription capture & vision extraction | 1 Capture · *Prescription Understanding* agent |
| **Shazan** | Drug knowledge base & safety rules | 2 Reconcile + 4 Screen · *Medication Identity* & *Clinical Evidence* agents |
| **Gishani** | Patients, clinical scenarios, evaluation & UX | 3 Contextualize + 5 Review · *Patient Context* agent · evaluation |

---

## 1. Shakil: Project lead, architecture & orchestration

**Goal:** make sure the pieces fit together, so that everyone's research and data plugs into one system.

### Planning
- Finalise hackathon scope (what is in and out of the demo) and the timeline with milestone dates.
- Set up the GitHub issue board, branching convention (`feature/<name>`), and PR review rule (one reviewer).
- Run weekly syncs and track the checklist at the bottom of this document.

### Research
- **LangGraph:** multi-agent patterns (supervisor/orchestrator vs. graph of nodes), tool calling, human-in-the-loop interrupts (needed for "human confirms uncertain text" and pharmacist sign-off), state persistence.
- **FastAPI:** project structure, async endpoints for image upload, background jobs.
- **Model choice:** compare LLM/vision providers on cost, rate limits, structured-output support and data-privacy terms. Coordinate with Ashfak's vision findings.
- **Next.js:** dashboard starter and how the frontend calls the API (REST vs. streaming updates).

### Design drafts
- **PostgreSQL schema:** `patients`, `allergies`, `active_medications`, `drugs`, `prescriptions`, `prescription_items`, `findings`, `audit_log`.
- **Shared data contracts:** JSON shapes passed between agents, so all four workstreams use the same fields:
  - Extraction output (drug name as written, strength, form, dose, frequency, confidence per field)
  - Reconciled medication (ingredient(s), RxCUI, catalogue ID)
  - Finding (type, severity, evidence/source, uncertainty, recommended action)
  - Audit event (who, what, when, decision)

### Deliverables
- [ ] `docs/ARCHITECTURE.md`: component diagram, agent graph, tech choices with reasons
- [ ] `docs/DATA_CONTRACTS.md`: JSON schemas above, shared with the team by end of Week 1
- [ ] DB schema draft (`project/db/schema.sql` or in ARCHITECTURE.md)
- [ ] Repo skeleton: `project/` folders, `requirements.txt`, `.env.example`, issue board

---

## 2. Ashfak: Prescription capture & vision extraction

**Goal:** know how reliably we can turn a prescription image into structured data, and have a labelled image set to prove it.

### Research
- Compare vision/OCR options (multimodal LLMs vs. traditional OCR + LLM parsing) on:
  - printed vs. handwritten prescriptions
  - low-quality phone photos (blur, glare, skew)
  - accuracy, speed, cost per image
- Sri Lankan prescription formats: typical layout, doctor shorthand, and abbreviations (`OD`, `BD`, `TDS`, `QDS`, `PRN`, `nocte`, `stat`, `mane`, etc.). Build an abbreviation glossary.
- Uncertainty handling: how to get per-field confidence, and when to send a field to "human confirms" instead of accepting it.
- Draft the extraction prompt and output schema (aligned with Shakil's contract).

### Data to gather
- **20–30 synthetic prescription images** using **only drugs from Shazan's catalogue**:
  - typed/printed, handwritten (team members write them), and deliberately poor-quality photos
  - include tricky cases: ambiguous handwriting, brand names, missing strength, unusual abbreviations
- **Ground-truth labels** for every image (what a perfect extraction should return).

### Deliverables
- [ ] `docs/research/vision_extraction.md`: options compared, results of a quick test on 5–10 images, recommendation
- [ ] `docs/research/abbreviations.md`: prescription abbreviation glossary
- [ ] `data/prescriptions/`: synthetic images
- [ ] `data/prescriptions/labels.json`: ground-truth extraction per image

---

## 3. Shazan: Drug knowledge base & safety rules

**Goal:** build the curated, cited reference data that the deterministic safety engine runs on. *The rules, not the LLM, decide which risks are triggered.*

### Research
- **RxNorm / RxNav:** drug-name normalisation, RxCUI lookup, brand → ingredient mapping. Note that the RxNav interaction API was discontinued in 2024, so it cannot be our interaction source.
- **openFDA Drug Label API:** which label sections (warnings, contraindications, drug interactions) we can cite as evidence, plus rate limits.
- **Sri Lankan local brands:** NMRA (National Medicines Regulatory Authority) registered-product list, and common brands seen in local pharmacies that are not in RxNorm.
- Other freely usable interaction references, and their licences. Record what we can legally use and cite.

### Data to gather
- **Curated 30–50 drug catalogue** covering common outpatient medicines plus every drug needed for the demo scenarios. Fields: brand name(s), active ingredient(s), strength, form, RxCUI (if available), drug class, source.
- **Interaction rules** (a deliberately limited set): drug A, drug B, severity, mechanism/effect, recommended action, source citation.
- **Allergy cross-reactivity classes:** e.g. penicillin allergy → amoxicillin, ampicillin; notes on penicillin ↔ cephalosporin, sulfonamides, NSAIDs.
- **Duplicate-ingredient cases:** different brands containing the same active ingredient (e.g. combination paracetamol products).

### Deliverables
- [ ] `docs/research/drug_data_sources.md`: each source, what it covers, limits, licence
- [ ] `data/drug_catalogue.csv`: catalogue (share the drug list with Ashfak and Gishani **early in Week 1**)
- [ ] `data/rules/interactions.csv`: every row with a source
- [ ] `data/rules/allergy_classes.csv`
- [ ] `data/rules/duplicates.csv` (or derived from shared ingredients in the catalogue)

---

## 4. Gishani: Patients, clinical scenarios, evaluation & UX

**Goal:** define what "working correctly" means, and give us realistic patients, test cases, and a pharmacist-centred design.

### Research
- **User research:** short interviews (or a questionnaire) with 2–3 pharmacists (community and/or hospital). Ask how they check prescriptions today, which mistakes worry them most, what an alert must show for them to trust it, and how long a review can take.
- **Clinical advisor:** reach out to a pharmacist or pharmacology lecturer who can review our scenarios and Shazan's rules.
- **Evaluation design:** for each metric in [PROJECT_DETAILS §5](PROJECT_DETAILS.md#5-evaluation-criteria), define exactly how it is measured and propose a target threshold to confirm with the clinical advisor.
- **UX:** look at how existing clinical decision support tools present alerts, and how they avoid alert fatigue.

### Data to gather
- **Synthetic patient profiles (15–20):** age, sex, allergies, active medications, pregnancy status, renal function. Some profiles must **deliberately miss fields** to test escalation.
- **Gold-standard test cases (20–30):** each pairs a patient with a prescription (coordinate with Ashfak) and records the expected findings:
  - the **penicillin allergy → amoxicillin** demo case
  - drug–drug interactions (various severities)
  - duplicate ingredients across brands
  - missing context, which should return "requires review"
  - clean prescriptions with **no** alert (needed to measure the false-alert rate)

### Deliverables
- [ ] `docs/research/user_research.md`: interview notes and key insights
- [ ] `docs/research/evaluation_plan.md`: metrics, how each is measured, proposed thresholds
- [ ] `data/patients.json`: synthetic patient profiles
- [ ] `data/test_cases.json`: gold-standard cases with expected findings
- [ ] Dashboard wireframes (Figma or images in `docs/design/`): prescription queue, alert list with evidence, uncertainty indicators, approve/escalate, audit trail

---

## Dependencies & hand-offs

```
Shakil ── data contracts (JSON schemas) ─────────────► everyone
Shazan ── drug catalogue (drug list) ────────────────► Ashfak (prescriptions), Gishani (patients, test cases)
Ashfak ── prescription images + labels ──────────────► Gishani (test cases)
Gishani ─ clinical advisor review ───────────────────► Shazan (rules sign-off)
Ashfak labels + Gishani test cases ──────────────────► evaluation set for validation phase
```

**Critical early items:** Shakil's data contracts and Shazan's drug list are needed by others. Aim to share both by **mid Week 1**.

## Ground rules

- **Synthetic data only.** No real patient names, prescriptions or identifiers, even from family or friends.
- **Every rule and claim cites a source.** Put the source in the data file itself, not only in the docs.
- **Unknown or conflicting means "requires review".** Never guess clinical data.
- Put research notes in `docs/research/` and datasets in `data/`. Open a PR so someone else reviews it.

## Timeline & sync

| When | Milestone |
|---|---|
| **Week 1, start** | Kick-off; confirm this split; Shakil sets up repo and board |
| **Week 1, mid** | Data contracts + drug list shared; pharmacist interviews scheduled |
| **Week 1, end** | Research docs drafted; first data samples committed |
| **Week 2, mid** | Catalogue, rules, patients, prescriptions and test cases complete |
| **Week 2, end** | Cross-review (each person reviews one other workstream); clinical advisor review; move to *Agent workflow* phase |

Cross-review pairs: **Shakil ↔ Ashfak**, **Shazan ↔ Gishani**.

**Weekly sync:** 30 minutes. Each person covers what's done, what's blocked, and what they need from someone else.

## Master checklist

- [ ] **Shakil:** scope & timeline, ARCHITECTURE.md, DATA_CONTRACTS.md, DB schema, repo skeleton
- [ ] **Ashfak:** vision_extraction.md, abbreviations.md, 20–30 prescription images, labels.json
- [ ] **Shazan:** drug_data_sources.md, drug_catalogue.csv, interactions.csv, allergy_classes.csv, duplicates
- [ ] **Gishani:** user_research.md, evaluation_plan.md, patients.json, test_cases.json, wireframes
