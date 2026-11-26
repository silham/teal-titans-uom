# Evaluation Plan

**Owner:** Gishani · **Workflow stage:** 5 Review · validation phase
**Status:** Draft v0.1. Metric definitions are proposed. **Thresholds are proposals only** until the clinical advisor confirms them. No results yet.

## 1. Question

How do we show, with numbers, that PharmaLens finds the risks it should, stays quiet when it should, and says "requires review" when it does not know?

This plan defines each metric in [PROJECT_DETAILS §5](../PROJECT_DETAILS.md#5-evaluation-criteria) so that two people scoring the same run get the same number.

## 2. Evaluation data

| Set | Owner | Size | Used for |
|---|---|---|---|
| Prescription images + `labels.json` | Ashfak | 20–30 | Extraction metrics (M1, M2) |
| `data/test_cases.json` (patient + prescription + expected findings) | Gishani | 20–30 | Screening metrics (M3–M6) |
| Timed runs of the same test cases | Whole team | all cases | M7 |

### Test-case mix (target for 24 cases)

| Category | Cases | Expected result |
|---|---|---|
| Drug–allergy conflict (includes the penicillin → amoxicillin demo, and one cross-reactive cephalosporin case) | 4 | Allergy finding |
| Drug–drug interaction: contraindicated or major | 5 | Interaction finding, correct severity |
| Drug–drug interaction: moderate | 3 | Interaction finding, correct severity |
| Duplicate ingredient or class (two brands, or a combination product) | 3 | Duplicate finding |
| Missing context (no allergy record, unknown current medicines, drug not in catalogue) | 3 | "Requires review", no guess |
| **Clean**: no risk present | 5 | **No alert** |
| Near-miss negatives (looks risky but is not, e.g. sulfonamide-antibiotic allergy + furosemide, penicillin allergy + azithromycin) | 1–2 | **No alert**, or review only where the rule says so |

Clean and near-miss cases make up about a quarter of the set on purpose. Without them the false-alert rate cannot be measured.

Every expected finding must point to a rule that exists: an `I0xx` ID in `interactions.csv`, a `DUP0xx` ID in `duplicates.csv`, or an `allergy_class` in `allergy_classes.csv`. Use only drugs from `drug_catalogue.csv`.

### Proposed test-case shape

A proposal for Shakil's `DATA_CONTRACTS.md`. Field names may change to match it.

```json
{
  "case_id": "tc_001",
  "category": "allergy",
  "patient_id": "pt_003",
  "prescription_id": "rx_001",
  "expected_findings": [
    {
      "type": "allergy",
      "rule_ref": "penicillin",
      "subjects": ["Amoxicillin"],
      "severity": "major"
    }
  ],
  "expected_outcome": "alert",
  "notes": "Demo case: recorded penicillin allergy, amoxicillin prescribed."
}
```

- `type`: `interaction` | `allergy` | `duplicate` | `missing_context`
- `expected_outcome`: `alert` | `requires_review` | `no_alert`
- Clean cases have `"expected_findings": []` and `"expected_outcome": "no_alert"`.

## 3. Metrics

A system finding **matches** an expected finding when the `type` is the same and the `subjects` (the ingredients involved) are the same set. Severity is scored separately (M4), so a right alert with the wrong severity still counts as found.

| ID | Metric | Definition | Data |
|---|---|---|---|
| **M1** | Extraction field accuracy | Correct fields ÷ all labelled fields, where a field is correct if its normalised `value` equals the label. Report overall, per field (drug, strength, form, dose, frequency, duration), and per image type (printed / handwritten / poor photo). | Images + labels |
| **M2** | Silent-error rate | Wrong fields that were **not** flagged `needs_review` ÷ all labelled fields. Defined in [vision_extraction.md §3](vision_extraction.md#3-comparison-criteria). This is the extraction number that matters most for safety. | Images + labels |
| **M3** | High-risk detection (sensitivity) | Expected findings that the system matched ÷ all expected findings of severity *contraindicated* or *major*, plus all allergy findings. Also report the same figure for all expected findings. | Test cases |
| **M4** | Severity agreement | Matched findings whose severity equals the expected severity ÷ all matched findings. | Test cases |
| **M5** | False-alert rate | Two figures: **(a)** system findings that match no expected finding ÷ all system findings; **(b)** clean and near-miss cases with at least one alert ÷ all clean and near-miss cases. | Test cases |
| **M6** | Evidence linkage | System findings that carry a non-empty `source` and a rule reference that exists in `data/rules/` ÷ all system findings. | Test cases |
| **M7** | Time to prepare a review | Median and worst-case seconds from image upload to findings shown, split into machine time and human confirmation time. | Timed runs |
| **M8** | Escalation on missing information | Missing-context cases that ended as `requires_review` with no invented value ÷ all missing-context cases. | Test cases |

### How to run it

1. **Extraction only (M1, M2):** run every image through the Capture stage with no human correction. Compare with `labels.json`.
2. **Screening only (M3–M6, M8):** feed the *ground-truth* extraction into Reconcile → Contextualize → Screen. This isolates the rules engine from OCR errors.
3. **End to end (all metrics, M7):** run from the image, with a team member doing the human confirmation step. Record what the human changed.
4. Repeat run 1 three times. LLM output varies, so report the range, not one number.
5. Keep raw outputs in `docs/research/eval_results/` (to be created) so every figure can be traced.

Reporting steps 2 and 3 separately shows where an error came from: a missed alert in step 3 that was caught in step 2 is an extraction problem, not a rules problem.

## 4. Proposed thresholds

Proposals for the clinical advisor to confirm or change ([user_research.md §4E](user_research.md#e-for-the-clinical-advisor-only)). They are targets for a prototype on our own test set, not claims of clinical accuracy.

| Metric | Proposed target | Reasoning |
|---|---|---|
| M1 field accuracy | ≥ 90% printed, ≥ 75% handwritten | Handwriting is hard, and published Sri Lankan samples show many prescriptions are barely legible [user_research.md §2.1](user_research.md#21-sri-lankan-prescriptions-are-often-hard-to-read-and-incomplete). The human-confirm step covers the gap. |
| M2 silent-error rate | ≤ 2% overall, **0** on drug name and strength | Drug name and strength are always shown for confirmation, so an unflagged error there is a design failure. |
| M3 high-risk detection | **100%** in screening-only runs; ≥ 90% end to end | The rules are deterministic. If the right drugs go in, every curated rule must fire. Any miss in screening-only is a bug. |
| M4 severity agreement | 100% | Severity is read from the rule file, not generated. |
| M5 false-alert rate | (a) ≤ 10%; (b) 0 clean cases with an alert | Alert fatigue is the main reason such tools are ignored [user_research.md §2.2](user_research.md#22-most-interaction-alerts-are-overridden). |
| M6 evidence linkage | 100% | A project rule: every alert cites a source. |
| M7 time to review | Machine time ≤ 30 s median | A guess. Replace with what pharmacists say is acceptable (interview question 2). |
| M8 escalation | 100% | A project rule: unknown means "requires review". |

## 5. Reporting

- Report **counts as well as percentages** (e.g. "11 of 12", not only "92%"). With 20–30 cases, one case moves a percentage by 3–5 points.
- List **every failure** with its case ID, what was expected, what happened and the likely cause. The proposal commits us to reporting failures and limitations.
- Group failures by cause: extraction error, name not reconciled, rule missing from the ruleset, rule fired wrongly, missing patient data handled badly.
- State the limits plainly: synthetic data, a test set written by the same team that wrote the rules, 50 drugs, no real pharmacy workflow, no external validation.

### Results table (to fill in)

| Metric | Screening only | End to end | Target | Met? |
|---|---|---|---|---|
| M1 Field accuracy | n/a | | | |
| M2 Silent-error rate | n/a | | | |
| M3 High-risk detection | | | | |
| M4 Severity agreement | | | | |
| M5a False alerts ÷ alerts | | | | |
| M5b Clean cases alerted | | | | |
| M6 Evidence linkage | | | | |
| M7 Median time (s) | n/a | | | |
| M8 Escalation | | | | |

## 6. Known weaknesses of this plan

- **Circularity.** The test cases are built from the same rule files the engine uses, so M3 mainly proves the pipeline works, not that the ruleset is clinically complete. The advisor's answer to "which important interactions are missing?" is the only check on completeness.
- **Small sample.** 20–30 cases cannot support statistical claims.
- **No baseline.** We do not measure how a pharmacist performs without the tool. If an interviewee agrees, timing them on 5 cases by hand would give a rough comparison for M7.

## 7. Open items

- [ ] Clinical advisor to confirm or change the thresholds in §4.
- [ ] Agree the test-case shape with Shakil (`DATA_CONTRACTS.md`).
- [ ] Write `data/patients.json` and `data/test_cases.json` to the mix in §2.
- [ ] Pair each test case with one of Ashfak's prescription images.
- [ ] Decide who scores, and have a second person re-score a sample.
