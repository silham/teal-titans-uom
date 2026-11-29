# PharmaLens: catch medication risks before dispensing

**Team Teal Titans · University of Moratuwa, Sri Lanka · Innodata AI Catalyst '26**

**▶ [Watch the demo video](https://youtu.be/EkOqbe2sc9U)**

**Live:** [pharmalens.silham.dev](https://pharmalens.silham.dev) · **Demo video:** [YouTube](https://youtu.be/EkOqbe2sc9U) · **Android apps:** [patient](https://github.com/silham/teal-titans-uom/releases/latest/download/pharmalens-patient.apk) · [pharmacy scanner](https://github.com/silham/teal-titans-uom/releases/latest/download/pharmalens-scanner.apk) · **Docs:** [Workflow](docs/Workflow.md) · [Architecture](docs/ARCHITECTURE.md)

PharmaLens is a second check at the pharmacy counter. It reads a prescription and matches each medicine to its active ingredient. It then checks the patient's allergies, current medicines and conditions, and shows the pharmacist each risk with its source and the place on the prescription it comes from. Five agents do the investigation. Fixed clinical rules, not a language model, decide which alerts appear. A pharmacist makes every decision.

![Pharmacist review: a major allergy alert for amoxicillin in a patient with a recorded penicillin allergy, with the reason, what to do, the highlighted prescription line, the patient record entry and the source](docs/screenshots/review.png)

## At a glance

| | |
|---|---|
| **Problem** | Pharmacists read handwritten prescriptions and local brand names under time pressure, often without the patient's history. Allergy conflicts, interactions, duplicates and overdoses get through. The WHO puts the cost of medication errors at about US$42 billion a year. |
| **What it does** | Captures a prescription from a photo, typed lines or an e-prescription code, then reconciles, screens and explains it. It routes uncertain text to a person and records every step. |
| **Where AI is used** | A vision model reads the prescription image into structured fields, and nothing else. Brand matching, patient context and screening are deterministic, so the same input always gives the same alerts, each naming its rule and source. |
| **Human in the loop** | Two pauses. Counter staff confirm uncertain fields before screening. The pharmacist approves, overrides each serious alert with a reason, or escalates to the prescriber. Approval is blocked while a major alert is open. |
| **Who uses it** | Counter staff, pharmacists, doctors, patients and administrators, on the web and two Flutter apps |
| **Built so far** | The full five-stage workflow, consent-based patient records, e-prescriptions, a community knowledge base, misuse monitoring, a hosted deployment and released Android apps. There are 587 automated tests. |
| **Screening results** | All 32 evaluation cases agree with their expected outcome, with no false alarms on 8 clean cases ([details](#evaluation)). |

## How it works

| # | Stage | Agent | What happens |
|---|---|---|---|
| 1 | **Capture** | Prescription Understanding | Reads the image with a vision model. Review triggers flag the drug name, strength, unknown abbreviations and missing fields for a person to confirm. |
| 2 | **Reconcile** | Medication Identity | Matches each name to the verified catalogue (brand to active ingredient, strength, form): exact, then similar spelling, else unresolved. |
| 3 | **Contextualize** | Patient Context | Reads allergies, current medicines and conditions through the consent gate, and asks staff for whatever is missing. |
| 4 | **Screen** | Clinical Evidence | Applies allergy, interaction, condition (pregnancy, kidney disease and others), dose-limit, duplicate and missing-context rules. |
| 5 | **Review** | Review Orchestrator | Routes between steps, pauses for people, ranks alerts and records the pharmacist's decision in an append-only audit trail. |

The workflow is a LangGraph graph with checkpoints in PostgreSQL, so a review survives a restart between pauses. What makes it agentic is that it routes on what it finds. It skips the confirmation step when nothing is uncertain and asks for missing patient context. If a corrected name still can't be identified, it asks once more. Anything still unresolved becomes a "requires review" item, never a guess. [Workflow.md](docs/Workflow.md) has the full flow.

## See it

**Counter staff confirm what was read.** The prescription line is outlined on the image. Drug name and strength are always highlighted, and screening runs only on confirmed values.

![Staff confirmation screen: the original prescription with line 1 outlined, and the medicine and strength fields highlighted with "Correct" buttons](docs/screenshots/confirm.png)

**Several risks, ranked.** This example is warfarin and ibuprofen for a patient with a recorded pregnancy. It raises four alerts: warfarin is contraindicated in pregnancy, ibuprofen in pregnancy is a major caution, the two together are a major interaction, and the ibuprofen dose is above the daily limit.

![Pharmacist review with a contraindicated alert for warfarin in pregnancy, followed by a major warfarin–ibuprofen interaction](docs/screenshots/multi.png)

**Every review shows how it was produced.** Each agent step is listed with the tool it used. Only the first step can use a model.

![Agent trace: nine steps by Prescription Understanding, Medication Identity, Patient Context, Clinical Evidence and Review Orchestrator](docs/screenshots/trace.png)

**A knowledge base that grows with care.** Doctors suggest medicines, allergy classes and interactions. Peers review them, an advisory AI check gathers RxNorm and openFDA evidence, and an administrator decides.

![Knowledge base browser listing catalogue medicines with their ingredients, type, origin and flags](docs/screenshots/kb.png)

<table>
<tr>
<td width="50%"><img src="docs/screenshots/landing.png" alt="PharmaLens landing page: Catch medication risks before dispensing"></td>
<td width="25%"><img src="web/public/apps/patient.jpg" alt="Patient app first-run screen: You decide who sees your record, with English, Sinhala and Tamil"></td>
<td width="25%"><img src="web/public/apps/scanner.jpg" alt="Pharmacy scanner app pairing screen"></td>
</tr>
<tr>
<td>Public site with app downloads</td>
<td>Patient app (English, Sinhala, Tamil)</td>
<td>Pharmacy scanner app</td>
</tr>
</table>

## What each person can do

| Role | Where | What they do |
|---|---|---|
| **Counter staff** | Web, scanner app | Start a review from an upload, a photo sent from a paired phone, typed lines or a patient's e-prescription code. Ask for the patient's consent by NIC or by scanning the patient's QR code. Confirm highlighted fields. |
| **Pharmacist** | Web | Work the queue, read alerts with evidence, then approve, override with a reason per alert, or escalate. Flag a rule that looks wrong. |
| **Doctor** | Web | Ask for consultation consent, then write an e-prescription that is screened while it is a draft. Sign it: the signed copy is sealed and can be filled once. The pharmacist's decision comes back to the doctor. Suggest and review knowledge-base entries. |
| **Patient** | App, web | Approve or decline each request and choose what to share. Keep their own record. See who looked, and stop access at any time. Show a one-time code instead of saying their NIC, and show e-prescriptions at any pharmacy. |
| **Administrator** | Web, with an emailed sign-in code | Verify pharmacy, clinic and professional registrations. Curate the knowledge base, including CSV bulk import. Review misuse alerts and access pauses. Read the full audit log. |

## Safety by design

- **Rules decide, not the model.** Each alert names its rule ID and source (openFDA label text, AAAAI guidance and similar). The model can add a review flag but can never remove one.
- **Uncertainty is shown, not hidden.** Fields the reader was unsure of are highlighted. Missing allergy, medicine or condition data becomes a "requires review" item. If the reader fails, staff type the lines.
- **No action without a person.** PharmaLens never dispenses, substitutes or changes a medicine. Only a pharmacist decides, and a serious alert needs a reason before approval.
- **Consent first.** A pharmacy sees a patient record only after the patient approves, for a limited scope and time. Every read goes through one audited gate.
- **Accountable.** The audit log is append-only: the database refuses updates and deletes. Signed e-prescriptions are sealed, and misuse rules can pause a member's access to records.

## Evaluation

**Screening** (`make eval`, 32 synthetic cases, [results](docs/research/eval_results/screening_20261129T170409Z.json)):

| Metric | Result | Target |
|---|---|---|
| High-risk issues detected (M3) | 18 of 18 | 100% |
| Severity agrees with expected (M4) | 27 of 27 | 100% |
| Unexpected findings (M5a) | 0 of 26 | ≤ 10% |
| Clean cases that raised an alert (M5b) | 0 of 8 | 0% |
| Findings linked to evidence (M6) | 26 of 26 | 100% |
| Missing information escalated (M8) | 4 of 4 | 100% |
| Overall outcome agrees | 32 of 32 | n/a |

**Reading handwritten prescriptions** (Gemini, 6 real handwritten prescriptions, 3 runs, [results](docs/research/eval_results/extraction_20261126T150713Z.json)): 92 of 93 labelled fields were read correctly on the readings the model returned. The one miss, a frequency read as `1-0-1` instead of `1-0-0`, was not flagged. Ten of the 18 attempts failed with API errors (503 and quota), and the workflow then falls back to typed entry.

These figures show that the pipeline works, not that the ruleset is clinically complete. The same team wrote the test cases and the rules, and engineering wrote the handwriting labels without a pharmacist checking them.

## Tech stack

| Layer | Technology |
|---|---|
| Web | Next.js: dashboard for staff, pharmacists, doctors and admins, plus a public landing page |
| Mobile | Flutter patient app and pharmacy scanner app with a shared Dart API client; signed Android APKs released by GitHub Actions |
| Backend | Python, FastAPI |
| Orchestration | LangGraph, with a Postgres checkpointer and `interrupt()` for the two human pauses |
| Data | PostgreSQL: accounts, consent, records, prescriptions, findings, append-only audit log |
| AI | Vision extraction through Claude, OpenAI or Gemini with a strict JSON schema, plus an offline mock. Advisory AI for knowledge-base checks and monitoring triage. |
| Safety engine | Pure Python rules over curated CSVs: 50 medicines, 24 interactions, 6 allergy classes, 26 condition rules, 37 dose limits, 7 duplicate groups |
| Hosting | Docker Compose on Coolify, with Caddy routing, backups and health checks |

## Run it locally

Needs Docker. Everything else runs in containers. The hosted site runs in production mode with no demo data: pharmacies and clinics register there and wait for an administrator to verify them. To try every flow with ready-made synthetic patients, run it locally:

```bash
cp .env.example .env     # set SESSION_SECRET and the demo passwords
make up                  # or: docker compose up -d --build
```

Open http://localhost:3100 and sign in as `staff`, `pharmacist`, `doctor`, `admin` or `patient`, with the passwords from `.env`. The administrator's sign-in code and other emails appear in the API log (`docker compose logs -f api`).

**Allergy demo.** As `staff`, choose *New prescription* and open *Demo: synthetic patients*. Pick *Nimal Perera*, who has a recorded penicillin allergy; the demo pharmacy already holds his consent. Upload `data/fixtures/prescriptions/rx_f001.png` and confirm the highlighted medicine and strength. Then sign in as `pharmacist`. The major allergy alert appears beside the line, with its source and the region of the prescription it refers to. Approval is blocked until the alert is overridden with a reason or escalated. The audit trail at the bottom records each step.

**Conditions and doses.** As `staff`, look up *Nadeesha Karunaratne*, who has a recorded pregnancy, and enter *Marevan* 5 mg, 1, OD: a contraindication alert appears. For any patient, *Brufen* 400 mg, 2, QDS gives a daily total of 3200 mg, which is above the dose limit. A patient with no recorded conditions gets a "conditions are not available" review for medicines such as ibuprofen and warfarin.

**E-prescription.** As `doctor`, go to *Patients* and ask for consultation consent with the NIC of *Ruwan Jayasinghe* (listed under *Demo: synthetic patients*). Approve it as `patient`, in the app or on the web. Then open his record, choose *Write a prescription*, pick the medicine from the catalogue, check it and sign. The patient app (*Prescriptions → Show at the pharmacy*) or the patient's web page shows a one-time code. As `staff`, choose *New prescription → E-prescription* and type the code, or scan it with a paired phone. The pharmacist's decision then appears on the doctor's *Prescriptions* page.

**Monitoring.** As `admin`, open *Monitoring*. Rules check the audit log every 10 minutes, or straight away with *Run checks now*. To see a pause, look up about 40 made-up NIC numbers as `staff` within an hour. The rate limit refuses the requests beyond 30, but they still count. The next check pauses that member's access to patient records; their prescription work goes on without records. Dismiss the alert to lift the pause.

```bash
make test       # all tests: rules engine, and the API end to end against Postgres
make eval       # screening evaluation; results go to docs/research/eval_results/
make eval-e2e   # reading + screening with the configured reader
```

By default the prescription reader is an offline mock that recognises the bundled sample images. To read other images with a model, set `EXTRACTOR_PROVIDER` in `.env` to `anthropic`, `openai` or `gemini`. Also set that provider's model ID and API key (`ANTHROPIC_MODEL` / `ANTHROPIC_API_KEY`, `OPENAI_MODEL` / `OPENAI_API_KEY`, `GEMINI_MODEL` / `GEMINI_API_KEY`). Images are then sent to an external service, so use synthetic prescriptions only.

## Repository layout

```
.
├── project/                    # FastAPI + LangGraph backend
│   ├── pharmalens/             # agents, graph, rules, kb, knowledge, extraction, access, monitoring, api, store, eval
│   ├── db/migrations/          # numbered SQL migrations, applied at start-up
│   └── tests/                  # 587 tests, including end to end against Postgres
├── web/                        # Next.js web app
├── mobile/                     # Flutter patient and scanner apps, shared Dart packages
├── data/
│   ├── drug_catalogue.csv      # 50-medicine catalogue
│   ├── rules/                  # interactions, allergy classes, conditions, dose limits, duplicates, engine policy
│   ├── prescriptions/          # handwritten sample prescriptions and their labels
│   └── fixtures/               # synthetic patients, test cases and printed prescription images
├── docs/                       # design, consent, operations and research documents; screenshots/
├── deploy/, docker-compose*.yml, Caddyfile   # local, hosted and Coolify stacks
├── scripts/                    # backups, restores, fixture images, brand assets, Android signing
└── .github/workflows/          # CI checks and Android APK releases
```

## Documentation

- [Workflow](docs/Workflow.md): the five stages, the agents and the human pauses
- [Architecture](docs/ARCHITECTURE.md): components, the workflow graph, decision rules and known limits
- [Data contracts](docs/DATA_CONTRACTS.md): data shapes and how the rule files are read
- [Consent and records](docs/CONSENT.md): who can see and change a patient's record, and e-prescriptions
- [Knowledge base](docs/KNOWLEDGE.md): suggesting, reviewing, flagging and curating entries
- [Monitoring](docs/MONITORING.md): misuse rules, access pauses and the admin review
- [Mobile apps](docs/MOBILE.md): the patient and scanner apps and their API contract
- [Operations](docs/OPERATIONS.md): running hosted, workers, backups and health checks
- [Project details](docs/PROJECT_DETAILS.md) and [Proposal](docs/Proposal.docx): problem, objectives and evaluation plan
- [Evaluation plan](docs/research/evaluation_plan.md) and [results](docs/research/eval_results/)

## Status and limits

Working end to end: the hosted web app, the released Android apps, and all five stages, from capture to decision, with consent, e-prescriptions, the knowledge base and monitoring.

- **Clinical sign-off is pending.** Rule severities, dose limits and condition rules are drafted by engineering from label and formulary text. They are marked `provisional` until a clinical advisor signs them off.
- **Small ruleset.** The catalogue has 50 medicines. Weight-based and renal dosing, weekly medicines and "as directed" doses are not checked.
- **Reading accuracy is early.** Gemini has been measured on 6 handwritten prescriptions; the Claude and OpenAI readers are tested against fake clients only. Drug name and strength are always confirmed by a person.
- **Not yet ready for real patients.** Patients and test cases are synthetic. The steps that still need people outside the code are legal review under Sri Lanka's Personal Data Protection Act, a prescription reader under a data processing agreement, clinical sign-off, a penetration test, an SMS provider, push notifications and app store submission. See [OPERATIONS.md](docs/OPERATIONS.md#still-not-done-and-outside-the-code).

## Team

| Member | Focus |
|---|---|
| Shakil | Project lead, architecture, agent orchestration, backend |
| Ashfak | Prescription capture and vision extraction |
| Shazan | Drug knowledge base and safety rules |
| Gishani | Patients, clinical scenarios, evaluation and UX |
