# Starter knowledge-base data

Three files for **Knowledge → Bulk import**. Upload all three together, check them, read the preview, then apply.

| File | Rows | Already shipped with the platform | New or changed |
|---|---|---|---|
| `medicines.csv` | 125 | 50 | 75 new products (24 extra strengths, 51 products of 44 new ingredients) |
| `allergy-classes.csv` | 7 | 1 unchanged | 5 extended, 1 new (fluoroquinolone) |
| `interactions.csv` | 80 | 24 | 56 new rules |

On a server running the shipped knowledge base the preview shows **132 to add, 5 to replace, 75 already live**.
Rows that are already live are skipped. On a test database all three applied cleanly, none of the 32 screening
test cases changed, and checking the files again showed all 212 rows as live.

## The five extended allergy classes

- `penicillin`: adds cloxacillin; cefixime and ceftriaxone as cross-reactive; removes a demo note from the advice.
- `cephalosporin`: adds cefixime and ceftriaxone.
- `macrolide`: adds erythromycin.
- `nsaid`: adds naproxen, mefenamic acid, meloxicam and celecoxib; advice updated to match.
- `opioid`: adds morphine.

Severities are unchanged.

## Not clinically approved: a pharmacist or clinician must review this

- **No dose limits or contraindication rules for the 44 new ingredients.** Those files cannot be imported. For
  example, naproxen in pregnancy or kidney disease, or ramipril in pregnancy, raises no condition warning.
  Extra strengths of ingredients already listed are covered by the existing rules.
- **Severity grades and advice** are a drafted reading of the label passages, not a published grading.
- **Sources are United States labels** (openFDA), not NMRA or BNF. Cloxacillin has no label there.
- **New products use the generic name only.** Add the local brand names that prescribers write.
- **Strengths and forms** have not been checked against the NMRA register.
- **Choices to confirm:** cloxacillin is not listed as cross-reactive for a cephalosporin allergy (flucloxacillin
  is not either); celecoxib raises a full alert in NSAID allergy, following its label's contraindication; the
  fluoroquinolone class and its major severity are new.
- RxNorm codes of new ingredients were looked up in RxNorm. The shipped rows are copied as they are, including
  their sources.

## Label versions read

| Drug | Label | Effective | Set ID |
|---|---|---|---|
| allopurinol | allopurinol | 20260604 | 0f8b97d0-4d0b-9f4a-e063-6294a90a033f |
| amiodarone | amiodarone hydrochloride | 20261026 | 0c9ee15a-5741-4aaa-8d80-c7bd2e45822e |
| atenolol | atenolol | 20241022 | 23e96396-85d3-0d8e-e063-6394a90a614d |
| atorvastatin | atorvastatin calcium | 20230407 | 01eadde8-37f3-4474-995f-22c1a65adf12 |
| azathioprine | azathioprine | 20250114 | 8429e025-b79d-dae7-e053-2a91aa0a7fe5 |
| bisoprolol | bisoprolol fumarate | 20241024 | 36b53e7f-e306-40a8-8d1b-d00695a4fe61 |
| captopril | captopril | 20250422 | 3362b7a8-026a-b277-e063-6394a90a9dc6 |
| carbamazepine | carbamazepine | 20250218 | 047bc284-060a-4db9-bf37-75d10f95a0a6 |
| celecoxib | celecoxib | 20260717 | 06076494-62ad-4f58-b8bb-7038fcfe3b12 |
| ciprofloxacin | ciprofloxacin | 20260327 | 18414c5a-8153-44f7-b27a-90c290af0a23 |
| clarithromycin | clarithromycin | 20261110 | 1cb8a78a-0f07-49e8-a23e-a77628006209 |
| clopidogrel | clopidogrel bisulfate | 20241206 | 2564e8ee-fa2d-49d1-9a1a-6f3eb1e74032 |
| codeine | codeine sulfate | 20251222 | 010905f9-3bcb-4b50-9fe8-a3ad0010f14c |
| diazepam | diazepam intensol | 20261001 | 1aaf9375-ae3d-4fed-9cd1-24102e00be1a |
| diclofenac | diclofenac sodium | 20250117 | 02e90e33-384f-4e29-b508-2503def22214 |
| digoxin | digoxin | 20250410 | 1b7e5c6e-e052-41b0-a4ce-05dfe62faaaf |
| erythromycin | erythromycin | 20240320 | 0277341c-8513-4317-9334-c242f97630c1 |
| esomeprazole | esomeprazole magnesium | 20240709 | 009794ae-8199-4176-9dc6-4c5e752d845c |
| fluconazole | fluconazole | 20261110 | 13804efd-7cb3-431f-a6a7-bd6d1da5889e |
| fluoxetine | fluoxetine hydrochloride | 20261015 | 06394c4b-99f4-4257-bf29-53c170c5a061 |
| glimepiride | glimepiride | 20261106 | 101cdc41-2131-4425-b550-6a0a60b5f4a4 |
| glyburide | glyburide-metformin hydrochloride | 20260115 | 486fec17-ff83-3bab-e063-6394a90a5ef0 |
| ibuprofen | ibuprofen | 20260217 | 0170876a-d8cd-4a2d-8397-db2acdf72ffb |
| isosorbide mononitrate | isosorbide mononitrate | 20260327 | 06839534-85b8-42aa-b0e3-079ed236be44 |
| itraconazole | itraconazole | 20260803 | 43ded1aa-f825-40fe-aa9a-addd36a07f06 |
| levofloxacin | levofloxacin | 20250304 | 05d179f5-b200-8597-e063-6394a90a10cc |
| lithium carbonate | lithium carbonate | 20260603 | 1a62d5ae-a4a3-4b10-8281-feba134bbe3a |
| mefenamic acid | mefenamic acid | 20260420 | d15733a9-d5fd-4d5f-86ce-e7ed8c706c7f |
| meloxicam | meloxicam | 20260429 | 1ab45be4-b2b9-4374-95ab-620e0f90fb70 |
| methotrexate | methotrexate | 20250227 | 2f20d43e-a4b3-a839-e063-6394a90ace38 |
| metoprolol | metoprolol tartrate | 20250123 | 09d23356-ddf9-4dbd-e063-6394a90a217a |
| metronidazole | metronidazole | 20260318 | 02046a22-a5eb-4bb7-bec7-e5a2aa55e142 |
| morphine | morphine sulfate | 20260301 | 2da87bfa-11fd-43e3-8fef-d16ebeb15680 |
| naproxen | naproxen | 20260129 | 000155a8-709c-44e5-a75f-cd890f3a7caf |
| phenytoin | phenytoin sodium | 20241220 | 29b8d0a2-a96e-46a5-e063-6394a90a7113 |
| potassium chloride | potassium chloride | 20260109 | 092ddee4-572d-4771-8d95-880cea01097e |
| sertraline | sertraline hydrochloride | 20191101 | 00179766-980b-44b0-99d3-1fee2bb27e37 |
| sildenafil | sildenafil | 20230502 | 15372a7c-2935-48dc-a55a-8966719b50be |
| simvastatin | simvastatin | 20190325 | 121b0e00-abb7-4e07-a7b2-311be89fabb7 |
| spironolactone | spironolactone | 20260826 | 122558a0-57bb-4195-9adf-d37b049cbfb5 |
| theophylline | theophylline | 20260129 | 48330a8e-be08-4d38-b8b1-d30fbd5a35de |
| tramadol | tramadol hydrochloride | 20260702 | 16053b28-c759-4914-93e6-2de0afe72445 |
| verapamil | verapamil hydrochloride | 20250325 | 18f6d349-8c5c-4443-ac65-16bf6619ecdc |
| warfarin | warfarin sodium | 20210729 | 2c8f47c6-a180-4ad8-b962-04069d2270cb |
