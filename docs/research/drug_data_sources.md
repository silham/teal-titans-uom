# Drug Data Sources

**Owner:** Shazan · **Workflow stages:** 2 Reconcile + 4 Screen · **Agents:** Medication Identity, Clinical Evidence
**Status:** Draft v0.1. Catalogue and rules drafted; **every row needs clinical-advisor sign-off** (Gishani is arranging the reviewer, see [TEAM_PLAN §4](../TEAM_PLAN.md)).

## 1. Why this exists

The safety engine is **deterministic**: the rules — not the language model — decide which risks fire ([Workflow.md](../Workflow.md)). That only works if the reference data underneath is curated, limited, and cited. This doc records every source we draw on, what it covers, its limits, and whether we are allowed to use and cite it. The data itself lives in `data/` and carries its own `source` column so a citation travels with each row, not just here.

> **Conditions and dose limits.** `contraindications.csv`, `condition_classes.csv` and `dose_limits.csv` cite the same openFDA labels and, for some doses, the BNF. They were drafted from label and formulary text by engineering, are all `provisional`, and have not been reviewed by a clinician. Some limits are deliberately conservative ceilings (for example ibuprofen 2400 mg/day against a 3200 mg/day label maximum); the `source` column says so.
>
> **Scope guard.** This is a *deliberately limited, independently reviewed* ruleset for a hackathon prototype — **not** a validated interaction engine ([PROJECT_DETAILS §3](../PROJECT_DETAILS.md)). Unknown or conflicting data must return **"requires review"**, never a guess.

## 2. Sources

### 2.1 RxNorm / RxNav — drug-name normalisation
- **Covers:** normalised ingredient names, brand → ingredient mapping, RxCUI identifiers, strength/form (via SCD/SBD concepts). Drives the **Medication Identity** reconcile step.
- **Access:** RxNav REST API and downloadable RxNorm files (U.S. NLM).
- **Limits:**
  - **The RxNav Drug Interaction API was discontinued in January 2024** — it cannot be our interaction source. RxNorm is used **only** for name/identifier normalisation.
  - RxNorm is U.S.-centric. Many Sri Lankan local brands and some ingredients (e.g. gliclazide) have **no RxCUI** or an incomplete one. Those rows leave `rxcui_ingredient` blank.
- **Licence:** RxNorm is produced by the NLM and is free to use; some source vocabularies within the full UMLS have their own terms, but the RxNorm subset we use is open.
- **Our use:** ingredient-level RxCUIs only. **All single-ingredient RxCUIs were verified against the live RxNav API on 2026-11-25** (`/REST/rxcui.json?name=<ingredient>&search=1`, confirmed by reverse name lookup where a value was unexpected). Four draft values were corrected: phenoxymethylpenicillin `8120 → 7984`, chlorpheniramine `2625 → 2400` (2625 is cloxacillin), and the previously blank flucloxacillin `→ 4448` (RxNorm "floxacillin") and gliclazide `→ 4816`. The three **combination products** (D004 amoxicillin+clavulanate, D015 co-trimoxazole, D046 codeine+paracetamol) have **no single ingredient RxCUI** and are intentionally left blank — they map to combination (SCD) concepts, not an ingredient.

### 2.2 openFDA Drug Label API — citable evidence
- **Covers:** structured sections of FDA Structured Product Labels — `boxed_warning`, `contraindications`, `warnings`, `drug_interactions`, `drug_and_or_laboratory_test_interactions`. These are what the **Clinical Evidence** agent cites back to the pharmacist as the "why".
- **Access:** `https://api.fda.gov/drug/label.json`. Rate limits: ~240 requests/min and 1,000/day without an API key; higher with a free key. We cache responses rather than calling live per review.
- **Limits:** U.S. labels, so a drug's local SmPC may differ. Label text is prose, not a machine-readable rule — a human curates each interaction row from it. Not every drug pair has a labelled interaction.
- **Licence:** openFDA data is U.S. Government work, **public domain** — safe to store, quote, and cite. This is our preferred legal path for interaction evidence.

### 2.3 Sri Lankan local brands — NMRA
- **Covers:** the National Medicines Regulatory Authority registered-product list — local brand names and the pharmacy brands seen on real Sri Lankan prescriptions that are absent from RxNorm.
- **Use:** fills the `brand_names` column for local products; these rows are tagged `NMRA` in `source` and have no RxCUI.
- **Limits:** no interaction or allergy data — registration only. Brand/strength availability must be confirmed; treated as provisional until the clinical advisor and pharmacist interviews (Gishani) confirm local usage.

### 2.4 Interaction / allergy reference literature
- **BNF (British National Formulary):** interactions and allergy/cross-reactivity guidance. Clinically authoritative and matches Sri Lankan BNF-style prescribing, **but licensed** — we use it to *decide* what a reviewed rule should say, and cite the **public openFDA label** as the stored evidence wherever possible, rather than reproducing BNF text.
- **ISMP / Joint Commission:** error-prone abbreviations and look-alike names (shared with Ashfak's [abbreviations.md](abbreviations.md)) — informs look-alike/`not_in_catalogue` routing, not clinical rules.
- **AAAAI / published reviews:** used for allergy cross-reactivity framing (e.g. penicillin ↔ cephalosporin ~1–2%). Cited in `allergy_classes.csv`.

## 3. What we can legally store and cite

| Source | Store the data? | Cite in UI? | Notes |
|---|---|---|---|
| RxNorm / RxCUIs | Yes | Yes | Free; verify values |
| openFDA label text | Yes | Yes | Public domain — primary evidence source |
| NMRA brand list | Yes (brand/strength) | Yes | Registration only, no clinical claims |
| BNF | No verbatim text | Reference by name only | Licensed; use to inform, don't reproduce |
| ISMP / Joint Commission lists | Yes (abbrev lists) | Yes | Public guidance |

## 4. Deliverables produced from these sources

| File | Built from |
|---|---|
| [`data/drug_catalogue.csv`](../../data/drug_catalogue.csv) | RxNorm (ingredient, RxCUI) + NMRA (local brands) |
| [`data/rules/interactions.csv`](../../data/rules/interactions.csv) | openFDA labels (evidence) + BNF (curation), reviewed |
| [`data/rules/allergy_classes.csv`](../../data/rules/allergy_classes.csv) | openFDA labels + AAAAI/BNF cross-reactivity |
| [`data/rules/duplicates.csv`](../../data/rules/duplicates.csv) | Shared active ingredients within the catalogue |

## 5. Open items / sign-off needed

- [x] Verify every `rxcui_ingredient` against RxNav (done 2026-11-25; 4 corrections applied; 3 combination products blank by design).
- [ ] Clinical advisor to sign off each interaction, allergy class, and duplicate rule (Gishani to arrange; cross-review pair Shazan ↔ Gishani).
- [ ] Confirm local brand names, strengths and forms against NMRA + pharmacist interviews.
- [ ] Share the drug list with **Ashfak** (prescription images) and **Gishani** (patients, test cases) early — it blocks both ([vision_extraction §8](vision_extraction.md#8-open-questions), [prescriptions README](../../data/prescriptions/README.md)).
- [ ] Decide any additional freely usable interaction reference with the team before expanding the ruleset.

## 6. Sources (full)

- U.S. NLM, **RxNorm** / **RxNav**: https://www.nlm.nih.gov/research/umls/rxnorm/ · RxNav API: https://rxnav.nlm.nih.gov/ · Interaction API retirement notice (Jan 2024): https://rxnav.nlm.nih.gov/
- **openFDA Drug Label API**: https://open.fda.gov/apis/drug/label/
- **NMRA** (National Medicines Regulatory Authority, Sri Lanka) registered products: https://nmra.gov.lk/
- **BNF** (British National Formulary) — interactions & allergy guidance (licensed): https://bnf.nice.org.uk/
- **ISMP** error-prone abbreviations: https://www.ismp.org/recommendations/error-prone-abbreviations-list
- **AAAAI** — drug allergy & cross-reactivity practice material: https://www.aaaai.org/
