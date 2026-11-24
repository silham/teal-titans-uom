# Synthetic Prescription Images

**Owner:** Ashfak · **Status:** Plan only. The images are waiting on Shazan's drug catalogue.

> **Synthetic only.** No real prescriptions, patient names or identifiers, even from family or friends. Use made-up names (e.g. "Patient A", "Dr. Test Perera").

## Planned set (20–30 images)

| Category | Count | How it's made |
|---|---|---|
| Printed / typed | 8–10 | Typed template, printed or screenshotted |
| Handwritten | 8–10 | Written by different team members (different handwriting) |
| Poor-quality photo | 5–8 | Photos of the above with blur, glare, skew, shadow, low light |

## Tricky cases to cover

- [ ] Ambiguous handwriting (look-alike drug names)
- [ ] Brand name instead of the generic
- [ ] Missing strength
- [ ] Error-prone notation: `U`, `µg`, trailing zero `1.0 mg`, `QD`, `OD`
- [ ] Local shorthand: `1-0-1`, `SOS`, `x 5/7`
- [ ] Several items, including a duplicate ingredient across two brands (coordinate with Shazan)
- [ ] The demo case: **amoxicillin** for the penicillin-allergy patient (coordinate with Gishani)
- [ ] A clean prescription with nothing tricky (the baseline)

## File naming

`rx_001.jpg`, `rx_002.jpg`, … with matching entries in `labels.json`, keyed by `prescription_id`, using the schema in [docs/research/extraction_schema.md](../../docs/research/extraction_schema.md).

## Dependencies

- Drug list: **Shazan** (`data/drug_catalogue.csv`). Use only drugs from it.
- Label format: **Shakil** (`docs/DATA_CONTRACTS.md`)
- Test-case pairing: **Gishani** (`data/test_cases.json`)
