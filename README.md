# PharmaLens — Agentic AI Prescription Safety Assistant

**Team Teal Titans · University of Moratuwa, Sri Lanka**
Innodata AI Catalyst '26 — Competition proposal, November 2026

PharmaLens is a pharmacist-in-the-loop intelligence layer that identifies potential medication risks **before dispensing**. It reads a prescription, reconciles drug names, checks patient context, screens for risks using deterministic clinical rules, and presents prioritized, evidence-linked alerts for a pharmacist to review.

> PharmaLens is an evaluation-ready hackathon prototype, **not** a production clinical system. AI never dispenses, substitutes, or approves anything — the pharmacist always makes the final decision.

## What it does

1. **Understand prescriptions** — extract medication details from an image or typed entry; humans confirm uncertain text.
2. **Detect medication risks** — drug–drug interactions, drug–allergy conflicts, drug–condition cautions (pregnancy, kidney disease, age and so on), dose limits, duplicate ingredients, and missing context.
3. **Support safer dispensing** — prioritized alerts with cited evidence, uncertainty indicators, and an audit trail.
4. **Grow the knowledge base** — doctors suggest medicines, allergy classes and interactions; peers review, an advisory AI check gathers evidence, and an administrator decides. Doctors and pharmacists flag problems.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | Next.js pharmacist dashboard + prescription upload |
| Mobile | Flutter patient app and pharmacy scanner app (iOS, Android), sharing a Dart API client |
| Backend | Python / FastAPI |
| Orchestration | LangGraph multi-agent workflow |
| Data | PostgreSQL (synthetic patients, drug catalogue, findings, audit logs) |
| AI | Document vision + structured extraction |
| Safety engine | Deterministic rules over curated, pharmacist-reviewed reference data |

## Run it

Needs Docker. Everything else runs in containers.

```bash
cp .env.example .env     # set SESSION_SECRET and the two demo passwords
make up                  # or: docker compose up -d --build
```

Open http://localhost:3100 and sign in as `staff`, `pharmacist`, `doctor`, `admin` or `patient` (passwords from `.env`; the administrator's sign-in code and other emails appear in the API log: `docker compose logs -f api`).

**Demo case:** as `staff`, choose *New prescription*, open *Demo: synthetic patients* and use *Nimal Perera* (recorded penicillin allergy; the demo pharmacy holds standing consent), then upload `data/fixtures/prescriptions/rx_f001.png`. Confirm the highlighted medicine and strength. Then sign in as `pharmacist`: the major allergy alert appears beside the line with its source and the region of the prescription it refers to. Approval is blocked until the alert is overridden with a reason or escalated. The audit trail at the bottom records each step.

**Conditions and doses:** as `staff`, look up *Nadeesha Karunaratne* (recorded pregnancy) and enter *Marevan* 5 mg, 1, OD: a contraindication alert. Enter *Brufen* 400 mg, 2, QDS for *Nimal Perera* (or any patient): the day's total, 3200 mg, is above the dose limit. A patient with no recorded condition also gets a "conditions are not available" review for medicines such as ibuprofen and warfarin. The rules are drafts marked provisional until a clinical advisor signs them off.

**E-prescription:** sign in as `doctor`. Under *Patients*, ask for consultation consent with the NIC of *Ruwan Jayasinghe* (listed under *Demo: synthetic patients*). Approve it as `patient` in the app or on the web, then open his record and choose *Write a prescription*. Pick the medicine from the catalogue, check it, and sign. In the patient app (*Prescriptions → Show at the pharmacy*), or on the patient's web page, a one-time code is shown. As `staff`, choose *New prescription → E-prescription* and type the code, or scan it with a paired phone. The pharmacist's decision then appears on the doctor's *Prescriptions* page.

**Monitoring:** sign in as `admin` and open *Monitoring*. Rules check the audit log every 10 minutes, or straight away with *Run checks now*. To see a pause, look up about 40 made-up NIC numbers as `staff` within an hour (the requests beyond 30 are refused by the rate limit and still count). The next check pauses that member's access to patient records, while their prescription work goes on without records. Dismiss the alert to lift the pause.

```bash
make test       # all tests (rules engine, API end to end against Postgres)
make eval       # screening-only evaluation; results go to docs/research/eval_results/
```

By default the prescription reader is an offline mock that recognises the bundled sample images. To read other images with a model, set `EXTRACTOR_PROVIDER` to `anthropic`, `openai` or `gemini` in `.env`, together with that provider's model ID and API key (`ANTHROPIC_MODEL` / `ANTHROPIC_API_KEY`, `OPENAI_MODEL` / `OPENAI_API_KEY`, `GEMINI_MODEL` / `GEMINI_API_KEY`). Images are then sent to an external service, so use synthetic prescriptions only.

## Repository layout

```
.
├── docker-compose.yml          # db + api + web
├── docker-compose.prod.yml     # hosted overlay (Caddy, HTTPS)
├── Makefile
├── project/                    # FastAPI + LangGraph backend
│   ├── main.py
│   ├── db/migrations/          # numbered SQL migrations, applied at start-up
│   ├── pharmalens/             # contracts, kb, rules, agents, extraction, graph, api, store, eval
│   └── tests/
├── web/                        # Next.js pharmacist dashboard
├── mobile/                     # Flutter apps and the shared Dart API client (see docs/MOBILE.md)
├── scripts/                    # fixture image generator
├── data/
│   ├── drug_catalogue.csv      # 50-drug catalogue (Shazan)
│   ├── abbreviations.json      # machine-readable abbreviation glossary
│   ├── rules/                  # interactions, allergy classes, duplicates, engine_policy (provisional)
│   └── fixtures/               # development placeholders for patients, test cases and images
└── docs/
    ├── ARCHITECTURE.md         # how the system is built
    ├── DATA_CONTRACTS.md       # shared data shapes and how the rule files are read
    ├── CONSENT.md, MONITORING.md, OPERATIONS.md, MOBILE.md
    ├── Workflow.md, PROJECT_DETAILS.md, TEAM_PLAN.md, Proposal.docx
    └── research/               # research drafts and eval_results/
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — components, the five agents, the workflow graph, decision rules, known limits
- [Data contracts](docs/DATA_CONTRACTS.md) — data shapes, how the rule files are read, open questions for the team
- [Consent and records](docs/CONSENT.md) — who can see and change a patient's record, and what must be true before real data
- [Operations](docs/OPERATIONS.md) — running hosted: workers, production checks, backups and restores, health checks, and what is still outside the code
- [Knowledge base](docs/KNOWLEDGE.md) — suggesting, reviewing, flagging and curating entries, and how approved ones reach screening
- [Monitoring](docs/MONITORING.md) — the misuse rules, access pauses, the admin review and what the AI triage sees
- [Mobile apps](docs/MOBILE.md) — the patient and pharmacy scanner apps, running them, the API contract, and setting up push notifications
- [Workflow](docs/Workflow.md) — the five-stage workflow and the agents behind it
- [Project details](docs/PROJECT_DETAILS.md) — problem, objectives, implementation, evaluation, safety boundaries
- [Team plan](docs/TEAM_PLAN.md) — who owns which planning, research and data-gathering tasks
- [Proposal](docs/Proposal.docx) — the original competition proposal

## Status

Working prototype of the full five-stage workflow, with these caveats:

- Patients, test cases and prescription images under `data/fixtures/` are engineering placeholders until the team's real synthetic sets arrive.
- Severities for allergy and duplicate rules and a few thresholds are provisional (`data/rules/engine_policy.csv`) and await clinical-advisor sign-off.
- The Claude, OpenAI and Gemini image readers are implemented and tested against fake clients, but none has yet been run against its live API; no accuracy figures exist for real or handwritten prescriptions.
- Evaluation figures so far come from the fixture set, which the same person wrote as the engine. They show the pipeline works, not that the ruleset is clinically complete.
