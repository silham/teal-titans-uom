# Vision Extraction Research

**Owner:** Ashfak · **Workflow stage:** 1 Capture · **Agent:** Prescription Understanding
**Status:** Draft v0.1. Options and test plan are written. **Test results are still to come** (they need the 5–10 test images).

## 1. Question

How reliably can we turn a prescription image (printed, handwritten or a poor phone photo) into structured medication data? And how do we know which fields to send to a human?

## 2. Options

| # | Approach | Examples | Strengths | Weaknesses |
|---|---|---|---|---|
| A | **Multimodal LLM, direct** (image to JSON) | Claude (Anthropic), GPT-4o-class (OpenAI), Gemini (Google) | One step. Reads layout and context. Handles messy handwriting better than classic OCR. Native structured / JSON output. | No true per-token confidence. Can "hallucinate" a plausible drug name. Per-image API cost. Patient images are sent to a third party (synthetic only for us). |
| B | **Cloud OCR, then LLM parsing** | Google Cloud Vision, AWS Textract, Azure AI Document Intelligence → LLM turns the text into JSON | Real per-word confidence scores. Mature handwriting support. Text boxes can highlight the source region in the UI. | Two calls (cost and latency). Loses some layout context. Still needs an LLM to structure the text. |
| C | **Open-source OCR, then LLM** | Tesseract, PaddleOCR, TrOCR (handwriting) | Free and can run locally (good for privacy). | Tesseract is weak on handwriting. More setup and tuning. Likely the lowest accuracy on phone photos. |
| D | **Hybrid: A + B** | LLM extracts. OCR word confidences and boxes are used for verification and highlighting. | Combines the LLM's understanding with real confidence signals. Supports "show original prescription evidence" (PROJECT_DETAILS §6). | Most complex. Two providers. |

## 3. Comparison criteria

For each option, measured on the same test images:

| Criterion | How we measure |
|---|---|
| Field accuracy | % of fields (drug, strength, form, dose, frequency, duration) that exactly match the ground truth, split by printed / handwritten / poor photo |
| Drug-name accuracy | % of drug names that resolve to the correct catalogue entry. This is the most safety-critical field. |
| Silent-error rate | % of **wrong** fields that were **not** flagged `needs_review`. This is the metric we most need to keep low. |
| Latency | seconds per image (median) |
| Cost | US$ per image, from the provider's current price page *(fill in at test time; prices change)* |
| Structured output | Native JSON-schema support? (yes / no) |
| Privacy terms | Data retention / training use for API inputs *(check each provider's current terms)* |

## 4. Quick test plan (5–10 images)

1. Make 5–10 **practice** prescriptions with common drugs (paracetamol, amoxicillin, metformin, etc.). They don't need to come from the final catalogue. Mix them: 3 printed, 3–4 handwritten, 2–3 poor photos (blur, glare, skew).
2. Write the ground truth for each, using the schema in [extraction_schema.md](extraction_schema.md).
3. Run each image through **A** (at least 2 LLM providers) and **B** (at least 1 cloud OCR + LLM), using the same prompt.
4. Score with the criteria in §3. Record the raw outputs in `docs/research/vision_test_results/` (to be created).
5. Write up the results in §6 and the recommendation in §7.

## 5. Uncertainty handling

LLM self-reported confidence ("I'm 90% sure") is **not well calibrated**, so we should not rely on it alone. Proposed layered approach. A field goes to **human confirmation** if *any* of these is true:

1. **Glossary rule:** the field contains an ⚠️ error-prone abbreviation or notation ([abbreviations.md](abbreviations.md)).
2. **Catalogue check:** the drug name does not exactly match a catalogue brand or ingredient, or the fuzzy match is close to two or more different drugs (e.g. look-alike names).
3. **Consistency check:** the strength or form is not one that exists for that drug in the catalogue.
4. **Self-consistency:** we extract 2–3 times (or with 2 models), and the runs disagree on the field.
5. **OCR confidence** (options B/D only): the word confidence is below a threshold *(threshold to be set from test results)*.
6. **Missing:** a required field (drug, strength, frequency) is absent or illegible.
7. **Model flag:** the model itself marks the field as uncertain. This can trigger review, but a missing flag never clears a field on its own.

**Default for the demo:** drug name and strength are always shown to the human for one-click confirmation. Other fields are confirmed only when flagged.

## 6. Results

*To do: fill this in after the quick test.*

| Option | Field acc. (printed / hand / poor) | Drug-name acc. | Silent-error rate | Latency | Cost/img |
|---|---|---|---|---|---|
| A1 | | | | | |
| A2 | | | | | |
| B1 | | | | | |

## 7. Recommendation

*Provisional, to be confirmed by §6:* start with **Option A** (a multimodal LLM with a JSON schema) to get the demo working fast, plus the rule-based checks in §5 (glossary + catalogue + self-consistency). Add **Option D** (OCR boxes) if time allows, because it lets the dashboard highlight where on the image each field came from. Model choice to be agreed with Shakil (he is comparing providers).

## 8. Open questions

- Which provider(s) does the team have API credits for? (Shakil)
- Final field names: align with `DATA_CONTRACTS.md` (Shakil)
- The drug catalogue is needed for check #2 (Shazan)
