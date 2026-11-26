# User Research & Alert UX

**Owner:** Gishani · **Workflow stages:** 3 Contextualize + 5 Review · **Agent:** Patient Context
**Status:** Draft v0.1. **Desk research only.** No pharmacist has been interviewed yet; §4 is the guide for those interviews and §5 is where the notes go.

## 1. Questions

1. How do pharmacists in Sri Lanka check a prescription today, and where does it go wrong?
2. What must an alert show for a pharmacist to trust it and act on it?
3. How do we avoid building one more alert system that people click through?

## 2. What published research says

### 2.1 Sri Lankan prescriptions are often hard to read and incomplete

| Study | Sample | Finding |
|---|---|---|
| Handwritten outpatient prescriptions, community pharmacies (Univ. of Peradeniya, 2024) [1] | 400 prescriptions, 4 urban and suburban community pharmacies | Only **30.5%** judged legible. Authors blame workload, tiredness and negligence, and recommend standard prescription writing or computer-generated prescriptions. |
| Aluthgama and Kandy study [2] | 200 prescriptions, 2 pharmacies | **49.5%** illegible. Non-standard abbreviations in **36.5%**. Incomplete units in **51%**. |
| Rural Anuradhapura, State Pharmaceutical Corporation outlet (2016) [3] | Prescriptions dispensed at one outlet | 65% "legible with effort", 9% illegible. The same paper reports prescription errors and potential drug–drug interactions. |

These are small, conveniently sampled studies, and the illegibility rate ranges from about 9% to about 50%. Treat them as indicative, not national figures.

**What this means for PharmaLens**
- The Capture stage cannot assume clean input. "Human confirms uncertain text" is a core path, not an edge case.
- Non-standard abbreviations and missing units are common enough that Ashfak's glossary and `missing_required` flags will fire often. The confirm step must be fast (one click per field).
- The demo should include a hard-to-read handwritten prescription, because that is the realistic case.

### 2.2 Most interaction alerts are overridden

- A review of 17 studies found clinicians override drug safety alerts in **49% to 96%** of cases. Overriding is often justified, and the authors say the fix is in the software and the organisation, not in blaming users [4].
- In Swiss community pharmacies, 289 of 510 relevant interaction alerts (about 57%) were overridden with no action. Most were minor or moderate in severity. Pharmacists who handled the prescription themselves overrode fewer alerts than those checking a technician's work [5].
- A panel of nine chain pharmacists judged about **81%** of computer-generated interaction alerts to be insignificant [6].

**What this means for PharmaLens**
- A system that fires on every catalogue match will be ignored. Our value is in showing fewer, better-explained alerts.
- A deliberately small ruleset (24 interaction rules, 6 allergy classes, 7 duplicate rules) is an advantage here: every rule can be one a pharmacist would agree matters.
- The false-alert rate is as important as the catch rate. See [evaluation_plan.md](evaluation_plan.md).

### 2.3 How alerts should be designed

Two sources give concrete, citable design guidance:

- **Phansalkar et al. (2010)** reviewed human factors principles for medication alerts and found that many basic principles are not followed in practice. They list 11 principles, including alarm philosophy, false alarms and placement [7]. These were later turned into the **I-MeDeSA** instrument (26 items across nine principles) for scoring an alert interface [8].
- **Payne et al. (2015)**, a 24-member expert workgroup, recommend consistent terminology, visual cues, minimal text and standardised formatting for interaction alerts. They also note that override rate alone says little about whether an alert works [9].

## 3. Design implications for the dashboard

These are proposals for the wireframes, drawn from §2. Each should be checked in the interviews.

| # | Guideline | Source | In the PharmaLens UI |
|---|---|---|---|
| 1 | Prioritise by severity, and make severity visible without reading | [7] [9] | Three tiers with colour **and** icon **and** word (never colour alone): *contraindicated / major* at the top, *moderate* below, informational collapsed. Matches the `severity` column in `interactions.csv`. |
| 2 | Keep alert text short and consistently structured | [9] | Fixed order for every alert: **what** (the two drugs or drug + allergy), **why** (mechanism in one line), **what to do** (recommended action). Maps to `mechanism_effect` and `recommended_action`. |
| 3 | Show the evidence | PROJECT_DETAILS §6 | A "Source" line on every alert (from the `source` column), plus the cropped region of the prescription image that the drug was read from. |
| 4 | Put the alert where the decision is made | [7] | Alerts sit beside the prescription item they concern, not in a separate tab. |
| 5 | Reduce false alarms | [4] [6] [7] | Only curated rules fire. No alert on LLM opinion alone. Duplicate alerts on the same pair are merged. |
| 6 | Make uncertainty look different from risk | Project scope | "Requires review" (missing or conflicting data) uses its own neutral style and wording, so it is not read as "danger" or as "all clear". |
| 7 | Ask for a reason on override, but make it cheap | [5] [9] | Approve / escalate / override. Override of a major alert needs a reason picked from a short list (e.g. *prescriber confirmed*, *patient already tolerating*, *monitoring in place*) plus optional free text. Written to the audit log. |
| 8 | Never block silently and never act alone | PROJECT_DETAILS §6 | No auto-substitution and no auto-dispensing. Every case ends with a named pharmacist's decision. |
| 9 | Score our own UI | [8] | Use the I-MeDeSA items as a self-check on the wireframes before the demo. |

## 4. Interview guide

**Who:** 2–3 registered pharmacists, ideally one community and one hospital dispensary. A pharmacology lecturer can stand in for one of them.
**Length:** 20–30 minutes each. **Record:** written notes only. No patient details and no real prescriptions leave the pharmacy.
**Consent line to read out:** "This is for a student hackathon project. We will not record your name or pharmacy unless you say we can. Please do not share any real patient information."

### A. Current practice
1. Walk me through what you do from the moment a prescription is handed over until the medicine is given out.
2. Roughly how many prescriptions do you check in a busy hour? How long does one take?
3. Who reads the prescription first: you or counter staff? When do you step in?
4. How often is a prescription hard to read? What do you do then (guess from context, ask a colleague, call the prescriber, ask the patient)?
5. How do you find out about the patient's other medicines and allergies? How often do you simply not know?

### B. Risks and mistakes
6. Which mistakes worry you most (wrong drug, wrong strength, interaction, allergy, duplicate ingredient under two brands)?
7. Can you describe a near miss you caught? What made you notice?
8. Which local brands or look-alike names cause the most confusion?
9. Which abbreviations do you see that are not standard? *(Show Ashfak's [abbreviations.md](abbreviations.md) and ask what is missing or wrong for Sri Lanka.)*

### C. Tools and alerts
10. Do you use any software or reference to check interactions today (BNF, an app, the POS system)? When do you actually open it?
11. If you have used a system that shows alerts: which did you ignore, and why?
12. What would an alert need to show for you to trust it? *(Probe: source, severity, what to do next, the original prescription.)*
13. How many alerts per prescription is too many?

### D. Reaction to PharmaLens *(show the wireframe or the penicillin → amoxicillin demo case)*
14. What is the first thing you look at on this screen? Is anything confusing?
15. Is anything missing that you would need before deciding?
16. Would you be comfortable with staff scanning the prescription and you confirming the extracted text? What would you want to double-check every time?
17. When should the system say "I don't know, please review" instead of giving an answer?
18. What would stop you using this in your pharmacy (time, cost, internet, trust, regulation)?

### E. For the clinical advisor only
19. Review the rules in `data/rules/` (interactions, allergy classes, duplicates): is each one correct, and is the severity right?
20. Which important interactions for these 50 drugs are missing?
21. Review the proposed thresholds in [evaluation_plan.md §4](evaluation_plan.md#4-proposed-thresholds). Are they reasonable for a prototype?

## 5. Interview notes

*To do: one block per interview.*

| Field | Interview 1 | Interview 2 | Interview 3 |
|---|---|---|---|
| Date | | | |
| Role and setting (community / hospital) | | | |
| Years of experience | | | |
| Prescriptions per busy hour | | | |
| Top worry | | | |
| Trust requirement for alerts | | | |
| Reaction to wireframe | | | |
| Abbreviations or brands to add | | | |

## 6. Key insights

*To do after the interviews. For now, the working assumptions from desk research are:*

1. Illegible and incomplete prescriptions are routine, so human confirmation must be quick.
2. Pharmacists often lack the patient's medication and allergy history, so "missing context" will be the most common finding.
3. Alert volume destroys trust. Fewer, cited, severity-ranked alerts are the product.

Each assumption should be marked **confirmed**, **changed** or **rejected** after the interviews.

## 7. Open items

- [ ] Find and schedule 2–3 pharmacists and one clinical advisor.
- [ ] Run interviews and fill in §5 and §6.
- [ ] Pass abbreviation and brand feedback to Ashfak and Shazan.
- [ ] Get clinical-advisor sign-off on Shazan's rules ([drug_data_sources.md §5](drug_data_sources.md#5-open-items--sign-off-needed)).
- [ ] Open each source below and check the figures before they are quoted in the final report. They were taken from abstracts and repository records.

## Sources

1. *A study on accuracy and completeness of handwritten outpatient prescriptions in Sri Lanka*, University of Peradeniya repository: https://ir.lib.pdn.ac.lk/handle/20.500.14444/7062
2. Prescription-writing study, Aluthgama and Kandy, *Tropical Journal of Pharmaceutical Research* 14(11): https://doi.org/10.4314/TJPR.V14I11.23
3. *Drug utilization, prescription errors and potential drug-drug interactions: an experience in rural Sri Lanka* (2016): https://www.ncbi.nlm.nih.gov/pmc/articles/PMC4921016/
4. van der Sijs H, Aarts J, Vulto A, Berg M. *Overriding of drug safety alerts in computerized physician order entry.* JAMIA 2006;13(2):138–147: https://pmc.ncbi.nlm.nih.gov/articles/PMC1447540
5. Drug interaction alert override in Swiss community pharmacies: https://www.pubmed.gov/17381663/
6. Murphy et al., AJHP 2004, as summarised by AHRQ (pharmacist panel rating of interaction alerts). Primary paper still to be located.
7. Phansalkar S, et al. *A review of human factors principles for the design and implementation of medication safety alerts in clinical information systems.* JAMIA 2010;17(5):493–501: https://pmc.ncbi.nlm.nih.gov/articles/PMC2995688
8. Zachariah M, et al. *Development and preliminary evidence for the validity of an instrument assessing implementation of human-factors principles in medication-related decision-support systems (I-MeDeSA).* JAMIA 2011: https://pmc.ncbi.nlm.nih.gov/articles/PMC3241174
9. Payne TH, et al. *Recommendations to improve the usability of drug-drug interaction clinical decision support alerts.* JAMIA 2015;22(6):1243–1250: https://doi.org/10.1093/jamia/ocv011
