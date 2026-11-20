# PharmaLens — Project Details

**Team:** Teal Titans, University of Moratuwa, Sri Lanka
**Event:** Innodata AI Catalyst '26 · Proposal dated November 2026

## 1. Problem & opportunity

The WHO estimates medication errors are associated with roughly **US$42 billion** in annual global costs [1]. PharmaLens targets preventable risks at the final dispensing checkpoint.

Pharmacists must interpret handwritten or printed orders, reconcile brand and generic names, consider current medicines and allergies, and spot clinically important conflicts — under time pressure, often with incomplete or siloed patient information.

### Key pain points

| Risk | What can go wrong |
|---|---|
| Drug–drug interactions | Concurrent medicines may increase toxicity or reduce effectiveness. |
| Drug–allergy conflicts | A prescribed ingredient may conflict with a recorded allergy. |
| Duplicate ingredients | Different brand names can repeat the same active ingredient. |
| Incomplete context | Missing history, age, pregnancy or renal information can conceal risks. |
| Ambiguous prescriptions | Handwriting, abbreviations and local brands can be misread or mismatched. |

### Who is affected

- **Primary users:** registered pharmacists in community pharmacies and hospital dispensaries.
- **Supporting users:** counter staff who scan, digitize and queue prescriptions under pharmacist supervision.
- **Beneficiaries:** patients, pharmacies and prescribers.

### The gap

Conventional interaction tools need correctly entered drug names and don't reconcile prescription images, brand ingredients, patient context and a clear review trail. PharmaLens joins these into one guided workflow, with uncertainty surfaced rather than hidden.

## 2. Objective

Demonstrate that an agentic, evidence-linked workflow can help a pharmacist identify and triage prescription risks more consistently — **without** automating diagnosis, treatment selection or final dispensing approval.

## 3. Technical design

- **Frontend:** Next.js pharmacist dashboard and prescription upload
- **Backend:** Python / FastAPI with LangGraph agent orchestration
- **Data:** PostgreSQL for synthetic patient records, medication catalogues, structured findings and audit logs
- **AI:** document vision and structured extraction
- **Safety engine:** deterministic rules connected to curated, pharmacist-reviewed reference records

### Data source caveats

- RxNorm can support drug-name normalization [2].
- openFDA provides selected label information [3].
- Neither is a comprehensive, validated interaction engine.
- RxNav's former interaction API was discontinued in 2024 [4].
- Clinical interaction coverage requires a **licensed source** or a **deliberately limited, independently reviewed ruleset**.

## 4. Hackathon delivery plan

| Phase | Deliverable |
|---|---|
| Foundation | Synthetic prescriptions and patient profiles; curated 30–50-drug test catalogue; clinical review of target scenarios. |
| Agent workflow | Image extraction, human verification, name reconciliation, allergy and interaction tool calls. |
| Experience | Prioritized alerts with evidence, uncertainty indicators, pharmacist approval and audit trail. |
| Validation & demo | Gold-standard simulated cases, error analysis, edge-case testing and a repeatable live demo. |

## 5. Evaluation criteria

- Medication extraction accuracy
- Correct identification of high-risk cases in the defined test set
- False-alert rate
- Proportion of alerts linked to a source
- Time to prepare a review
- Successful escalation when information is missing

Thresholds are to be set with clinical advisors; both failures and limitations will be reported.

## 6. Safety, privacy & scope boundaries

- Use **synthetic** patient data for the demo.
- Require **pharmacist sign-off**.
- Prevent automatic dispensing or drug substitution.
- Show original prescription evidence.
- Maintain role-based access and auditable actions.
- Treat unknown or conflicting data as **"requires review"**.
- No claim of clinical-grade accuracy without external validation and regulatory review.

## 7. Anticipated impact & future direction

The prototype aims to reduce missed context and improve the consistency of pharmacist review. After clinical validation, PharmaLens could integrate with pharmacy POS systems, support locally verified brands, and expand to broader contraindication and dose checks.

## References

1. WHO, *Medication Without Harm*
2. U.S. NLM, RxNorm
3. openFDA, Drug Label API
4. NLM, RxNav FAQs (interaction API status)
