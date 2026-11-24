# Extraction Output Schema & Prompt (Draft)

**Owner:** Ashfak · **Status:** Draft v0.1. **Proposal for Shakil's `DATA_CONTRACTS.md`.** The field names may change to match it.

## 1. Output shape

Every extracted field follows the same pattern, so the UI and the review routing can treat them all the same way:

```json
{
  "value": "normalised value or null",
  "raw_text": "exactly as written on the prescription",
  "confidence": "high | medium | low",
  "needs_review": true,
  "review_reasons": ["error_prone_abbreviation"]
}
```

Full extraction for one prescription:

```json
{
  "prescription_id": "rx_001",
  "source_image": "data/prescriptions/rx_001.jpg",
  "prescriber": { "value": null, "raw_text": "Dr. A. Perera", "confidence": "medium", "needs_review": false, "review_reasons": [] },
  "date":       { "value": "2026-11-20", "raw_text": "20/11/26", "confidence": "high", "needs_review": false, "review_reasons": [] },
  "items": [
    {
      "line_no": 1,
      "drug_name": { "value": "Amoxicillin", "raw_text": "Amoxil", "confidence": "high", "needs_review": true, "review_reasons": ["always_confirm_drug"] },
      "strength":  { "value": "500 mg", "raw_text": "500mg", "confidence": "high", "needs_review": true, "review_reasons": ["always_confirm_strength"] },
      "form":      { "value": "capsule", "raw_text": "cap", "confidence": "high", "needs_review": false, "review_reasons": [] },
      "dose":      { "value": "1", "raw_text": "i", "confidence": "medium", "needs_review": false, "review_reasons": [] },
      "frequency": { "value": "3/day", "raw_text": "TDS", "confidence": "high", "needs_review": false, "review_reasons": [] },
      "duration":  { "value": "5 days", "raw_text": "x 5/7", "confidence": "high", "needs_review": false, "review_reasons": [] },
      "route":     { "value": "oral", "raw_text": null, "confidence": "low", "needs_review": false, "review_reasons": ["inferred_from_form"] },
      "as_needed": { "value": false, "raw_text": null, "confidence": "high", "needs_review": false, "review_reasons": [] }
    }
  ],
  "unreadable_regions": ["line 3, right side: illegible"],
  "image_quality": "good | fair | poor"
}
```

Notes:
- `drug_name.value` is the name as best read. Mapping to an ingredient / RxCUI happens later, in the **Medication Identity** agent (Shazan's catalogue), not here.
- `confidence` uses words, not numbers, because LLM numeric confidence is not calibrated (see [vision_extraction.md §5](vision_extraction.md#5-uncertainty-handling)).
- `needs_review` is final only **after** the rule checks run. The model's value is only one input.

### Review reason codes

`always_confirm_drug`, `always_confirm_strength`, `error_prone_abbreviation`, `unknown_abbreviation`, `illegible`, `missing_required`, `not_in_catalogue`, `lookalike_drug`, `strength_not_available`, `runs_disagree`, `low_ocr_confidence`, `inferred_from_form`, `model_flagged`

## 2. Extraction prompt (draft v0.1)

```
You are extracting medication details from a prescription image for a
pharmacist-review system. You do NOT give clinical advice.

Rules:
1. Extract every medication line. For each field return "raw_text" exactly
   as written (keep abbreviations, spelling, and punctuation) and a
   normalised "value".
2. Never guess. If a field is illegible, ambiguous, or absent, set
   "value": null, "needs_review": true and give a reason code.
3. Do not correct a drug name to a different drug. If the handwriting could
   be two different medicines, set "needs_review": true with "lookalike_drug".
4. Use the abbreviation glossary below for normalisation. Any abbreviation
   not in it → "needs_review": true, "unknown_abbreviation".
5. Rate "confidence" as high / medium / low based on legibility only.
6. Note any region you could not read in "unreadable_regions".
7. Return ONLY JSON matching the provided schema.

Glossary:
{abbreviations_table}
```

The glossary is put in from [abbreviations.md](abbreviations.md) at runtime. The JSON schema is passed through the provider's structured-output feature, not pasted into the prompt.
