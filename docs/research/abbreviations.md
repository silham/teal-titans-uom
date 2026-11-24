# Prescription Abbreviation Glossary

**Owner:** Ashfak · **Status:** Draft v0.1. Sri Lankan usage still needs to be confirmed in pharmacist interviews (see Gishani's `user_research.md`).

This glossary serves the **Prescription Understanding** agent in two ways:

1. **Extraction:** the vision step keeps the abbreviation exactly as written (`raw_text`) and also gives a normalised meaning.
2. **Review routing:** anything marked ⚠️ *error-prone* or *ambiguous* is always sent to **human confirmation**, even when OCR confidence is high.

Sri Lankan prescriptions mostly follow British (BNF-style) conventions, mixed with some South Asian shorthand such as `1-0-1` and `SOS`.

## 1. Frequency / timing

| As written | Latin / origin | Meaning | Normalised | Notes |
|---|---|---|---|---|
| `OD` | omne in die | once daily | `freq: 1/day` | ⚠️ In US usage `OD` means **right eye**. Treat as once daily only when the form is oral. |
| `mane` / `om` | mane / omni mane | in the morning | `1/day, morning` | |
| `nocte` / `on` | nocte / omni nocte | at night | `1/day, night` | |
| `BD` / `BID` | bis die | twice daily | `2/day` | |
| `TDS` / `TID` | ter die sumendum | three times daily | `3/day` | |
| `QDS` / `QID` | quater die sumendum | four times daily | `4/day` | |
| `QD` | quaque die | once daily | `1/day` | ⚠️ ISMP: mistaken for `QID`. Always confirm. |
| `QOD` / `EOD` | — | every other day | `every 48 h` | ⚠️ ISMP: QOD is mistaken for QD/QID. Always confirm. |
| `q4h`, `q6h`, `q8h` | quaque … hora | every 4 / 6 / 8 hours | `interval_h: n` | |
| `HS` | hora somni | at bedtime | `1/day, bedtime` | ⚠️ ISMP: can be misread as "half-strength". |
| `stat` | statim | immediately, once | `once, now` | |
| `PRN` | pro re nata | as needed | `as_needed: true` | A max dose or indication should accompany it. Flag if it is missing. |
| `SOS` | si opus sit | if needed | `as_needed: true` | Common in South Asia. Treat like PRN. |
| `AC` | ante cibum | before food | `with_food: before` | |
| `PC` | post cibum | after food | `with_food: after` | |
| `1-0-1`, `1-1-1`, `0-0-1` | South Asian shorthand | doses at morning-noon-night | e.g. `1-0-1` = 1 morning + 1 night | Can also be `½-0-½`. Some prescribers write it in a different order, so confirm in interviews. |
| `1-0-1 x 5d` | — | as above, for 5 days | `duration: 5 d` | |

## 2. Duration

| As written | Meaning | Notes |
|---|---|---|
| `x 5/7` | for 5 days | `/7` = days |
| `x 2/52` | for 2 weeks | `/52` = weeks |
| `x 1/12` | for 1 month | `/12` = months |
| `x 5d`, `5 days` | for 5 days | |
| `cont.` | continue (ongoing) | Duration unknown. Flag for review if it matters to the rule. |

## 3. Route

| As written | Meaning | Notes |
|---|---|---|
| `PO` / `oral` | by mouth | |
| `SL` | sublingual | |
| `PR` | rectal | |
| `PV` | vaginal | |
| `IM` / `IV` / `SC` | intramuscular / intravenous / subcutaneous | ⚠️ ISMP: `SC`/`SQ` can be misread. Confirm if handwritten. |
| `top.` | topical | |
| `inh.` | inhaled | |
| `neb.` | nebulised | |
| `OS` / `OD` / `OU` (eye) | left / right / both eyes | ⚠️ Collides with `OD` = once daily. ISMP recommends spelling these out. |
| `AS` / `AD` / `AU` (ear) | left / right / both ears | ⚠️ Confused with the eye codes. |

## 4. Dosage form

| As written | Meaning |
|---|---|
| `tab` / `T.` | tablet |
| `cap` / `C.` | capsule |
| `syr` | syrup |
| `susp` | suspension |
| `inj` | injection |
| `oint` / `ung` | ointment |
| `cr` | cream |
| `gtt` | drops |
| `MDI` | metered-dose inhaler |
| `SR` / `XR` / `ER` / `MR` / `CR` | sustained / extended / modified / controlled release |

⚠️ Release-form suffixes change the ingredient's dosing. Extract them as part of the **form**, not the name, and confirm whenever they are present.

## 5. Quantity & dose notation

| As written | Meaning | Notes |
|---|---|---|
| `i`, `ii`, `iii` | 1, 2, 3 (units) | Roman numerals. Common in handwriting. |
| `½`, `1/2` | half | |
| `mg`, `g`, `mcg` / `µg` | milligram, gram, microgram | ⚠️ `µg` can be misread as `mg` (1000× error). Always confirm. |
| `ml` / `mL` | millilitre | |
| `U` / `IU` | units | ⚠️ ISMP / Joint Commission "Do Not Use": `U` misread as 0 or 4. Always confirm. |
| `1.0 mg` | trailing zero | ⚠️ Can be misread as 10 mg. Always confirm. |
| `.5 mg` | missing leading zero | ⚠️ Can be misread as 5 mg. Always confirm. |
| `c̄` / `s̄` | with / without | |
| `qs` | sufficient quantity | |

## 6. Prescription structure

| As written | Meaning |
|---|---|
| `Rx` | take (start of the medication list) |
| `Sig.` | directions to the patient |
| `Disp.` | quantity to dispense |
| `NKDA` / `NKA` | no known drug allergies / no known allergies |
| `Dx` | diagnosis |

## Rules for the extraction agent

1. **Never drop `raw_text`.** Always keep the original characters next to the normalised value.
2. **Ambiguous or error-prone means human confirmation.** Every ⚠️ row above sets `needs_review: true`, whatever the model's confidence.
3. **Abbreviations not in this glossary** set `needs_review: true` with reason `unknown_abbreviation`. The agent must never guess.
4. Local shorthand that needs confirming in interviews: `1-0-1` ordering, `SOS`, and local brand short names.

## Sources

- ISMP, *List of Error-Prone Abbreviations, Symbols, and Dose Designations*. https://www.ismp.org/recommendations/error-prone-abbreviations-list
- The Joint Commission, *Official "Do Not Use" List*. https://www.jointcommission.org/
- BNF (British National Formulary), *Abbreviations and symbols / Latin abbreviations* guidance
- To add: Sri Lankan pharmacist interview notes (Gishani) and NMRA guidance, if any is available
