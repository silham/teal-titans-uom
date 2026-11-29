# PharmaLens Architecture

**Owner:** Shakil · **Status:** v0.2, matches the code on `feature/commercial-phase1` (accounts, organisations and consent added; see [CONSENT.md](CONSENT.md)).

PharmaLens is a prototype. It runs on synthetic data, and a pharmacist makes every decision. Nothing in the system dispenses, substitutes or approves a medicine.

## 1. The one rule the design follows

> The clinical safety rules, not the language model, determine which documented risks are triggered. ([Workflow.md](Workflow.md))

So a model is used in exactly one place: reading a prescription image into text. Everything after that is ordinary, deterministic Python over the curated files in `data/`. The same input always gives the same findings, and every finding names the rule and source it came from.

## 2. Components

```
Browser ── Next.js (web/) ──/api proxy──► FastAPI (project/) ──► LangGraph workflow
                                               │                    ├─ extraction provider (the only model call)
                                               │                    └─ pure pipeline: reconcile → contextualize → screen
                                               ▼
                                         PostgreSQL: accounts, organisations, consent, patients,
                                         prescriptions, findings, append-only audit_log,
                                         LangGraph checkpoints
Patient record reads and writes go through one gate, pharmalens/access.py (consent check + audit).
```

| Part | Where | Notes |
|---|---|---|
| Dashboard | `web/` | Next.js. Talks only to its own origin; `/api` is proxied to FastAPI, so there is no CORS. |
| API | `project/pharmalens/api/` | FastAPI, one router per area (`api/routers/`). Web: session cookie. Mobile: bearer + rotating refresh tokens. Accounts are patients, professionals (members of a pharmacy or clinic with roles `owner`, `pharmacist`, `staff`, `doctor`) or administrators. |
| Consent gate | `project/pharmalens/access.py` | The only code that reads or writes a patient record (entries in `store/record.py`). Checks the grant, keeps to its scope, audits every read and change, keeps dispensing records. See [CONSENT.md](CONSENT.md). |
| Workflow | `project/pharmalens/graph/` | LangGraph, one thread per prescription, checkpointed in Postgres. |
| Rules engine | `project/pharmalens/rules/` | Pure functions. No database, no model. |
| Knowledge base | `project/pharmalens/kb/` | Loads and cross-checks the CSVs in `data/`; refuses to start on inconsistent data. Approved entries are layered over the files. |
| Community knowledge base | `project/pharmalens/knowledge/` | Doctor suggestions, peer review, evidence from RxNorm and openFDA with an advisory AI check, flags, administrator curation, live reload across workers. See [KNOWLEDGE.md](KNOWLEDGE.md). |
| Extraction | `project/pharmalens/extraction/` | Provider interface, offline mock, Claude, OpenAI and Gemini adapters, review triggers. |
| Storage | `project/pharmalens/store/`, `project/db/migrations/` | psycopg 3, plain SQL, no ORM. Numbered migrations applied at start-up under an advisory lock. |
| Monitoring | `project/pharmalens/monitoring/` | Fixed rules over audit metadata raise alerts and, at hard thresholds, pause a member's access to patient records; an advisory AI step ranks open alerts from counts only. See [MONITORING.md](MONITORING.md). |
| Operations | `project/pharmalens/{events,observability,ops}.py`, `store/locks.py` | Cross-worker run locks and progress events, request ids and logs, `/readyz` and `/metrics`, and the operator commands `create-admin` and `verify-restore`. |
| Email | `project/pharmalens/notify/` | Console sender (development, tests) or SMTP. SMS is a stub. |
| Evaluation | `project/pharmalens/eval/` | Metrics M1–M8 from [evaluation_plan.md](research/evaluation_plan.md). |

## 3. The five agents

Each agent is a Python module with typed functions. Each call is recorded as a step in the prescription's trace, which the dashboard shows under "How this review was produced".

| Agent | Stage | What it does | Uses a model? |
|---|---|---|---|
| Prescription Understanding | 1 Capture | Reads the image through the configured provider, then applies the review triggers | Yes, for reading only |
| Medication Identity | 2 Reconcile | Matches the name as read to the catalogue: exact, then similar spelling, else unresolved | No |
| Patient Context | 3 Contextualize | Reads allergies, current medicines and conditions through the consent gate; asks for what is missing or not shared | No |
| Clinical Evidence | 4 Screen | Applies allergy, condition, interaction, dose, duplicate and missing-context rules | No |
| Review Orchestrator | 5 Review | Routes between steps, pauses for people, validates and records the decision | No |

The orchestration is deterministic on purpose. What makes the workflow more than a lookup is that it routes on what it finds: it skips confirmation when nothing is uncertain, asks staff for missing patient context, asks once more when a corrected name still cannot be identified, and turns anything unresolved into a "requires review" finding instead of a guess.

## 4. Workflow graph

```
extract → reconcile_prelim → contextualize → prepare_confirmation
            ├─ nothing uncertain ───────────────────────────────┐
            └─ await_confirmation ⏸ → apply_confirmation ────────┤
                                                                 ▼
        prepare_confirmation ◄── corrected name unresolved ── reconcile
                                 (asked once more, then stops)   │
                                                                 ▼
                 screen → prepare_review → await_decision ⏸ → finalize
```

- ⏸ marks the two human pauses, implemented with LangGraph `interrupt()` and resumed with `Command(resume=...)`.
- The two `await_*` nodes contain only the `interrupt()` call, because LangGraph re-runs a node from its first line on resume.
- Every database write in a node is an upsert or a replace, so a node can re-run after a crash.
- Checkpoints live in Postgres (`AsyncPostgresSaver`), so a review survives an API restart between pauses. A test covers this.
- Stages 2–4 are also available as one pure function, `pharmalens.pipeline.run_screening(extraction, patient, kb)`. The screening-only evaluation calls it directly.

Verified on `langgraph` 1.2.24 and `langgraph-checkpoint-postgres` 3.2.1 (pinned in `project/requirements.txt`).

## 5. Human pauses and decision rules

**Pause 1, staff confirmation.** Staff see each extracted field with the text as written. Fields raised by a review trigger are highlighted and must each be confirmed or corrected before the form can be sent. Drug name and strength are always highlighted when the prescription came from an image. Corrections are audited field by field with the before and after values.

**Pause 2, pharmacist decision.** The rules are enforced in the API and again inside the graph:

| Action | Allowed when | Result |
|---|---|---|
| Approve | No major or contraindicated alert is open | `approved` |
| Override | Every major or contraindicated alert has its own reason (`other` needs a note) | `approved_with_override` |
| Escalate | Always | `escalated` (refer back to the prescriber) |

Only the `pharmacist` role can decide.

**From an e-prescription.** A review can start from an e-prescription a doctor signed (see [CONSENT.md](CONSENT.md#e-prescriptions)). It runs the same graph as typed entry, with lines taken from the signed prescription. At pause 1 staff answer the questions about the patient but cannot change the lines. In `finalize`, an approval or override first takes the prescription's single fill with one atomic update, so a re-run of the node is safe and a second pharmacy cannot fill it too. The decision is then reported to the prescriber (`e_prescription_outcomes`), for an escalation as well. The doctor's own draft is screened with `run_screening` directly, never through the graph, because the graph reads the record for dispensing.

## 6. Review triggers

Applied after any provider, in `extraction/review_triggers.py`. A model can add a flag; nothing a model says can remove one.

| Trigger | Reason code |
|---|---|
| Drug name or strength read from an image | `always_confirm_drug`, `always_confirm_strength` |
| Required field missing (name, strength, dose, frequency) | `missing_required` |
| Name not in the catalogue / matched only by similar spelling | `not_in_catalogue` / `lookalike_drug` |
| Strength ten times or more away from the catalogue strength | `strength_not_available` |
| Error-prone abbreviation or notation in the text as written | `error_prone_abbreviation` |
| Frequency or strength text that cannot be parsed | `unknown_abbreviation` |
| Low confidence, or flagged by the reader without a reason | `model_flagged` |

Not implemented: `runs_disagree` (double extraction) and `low_ocr_confidence` (needs the OCR hybrid, which is out of scope).

## 7. Extraction providers

`EXTRACTOR_PROVIDER` selects one. Model IDs are configuration, never code.

| Provider | State | Notes |
|---|---|---|
| `mock` | Works offline (default) | Recognises the bundled fixture images by hash. Any other image yields an empty reading and staff type the lines in. No image leaves the machine. |
| `anthropic` | Implemented, **not yet run against the live API** | Claude vision with schema-constrained output. Needs `ANTHROPIC_MODEL` and credentials. |
| `openai` | Implemented, **not yet run against the live API** | Responses API with a strict schema. Needs `OPENAI_MODEL` and `OPENAI_API_KEY`. Sent with `store=False`. |
| `gemini` | Implemented, **not yet run against the live API** | `generate_content` with a JSON schema. Needs `GEMINI_MODEL` and `GEMINI_API_KEY`. Gemini reports boxes as `[ymin, xmin, ymax, xmax]` on a 0–1000 scale; the adapter converts them to pixels. |

All three real providers get the same prompt and the same output schema (`LlmExtraction` in `extraction/base.py`), and their results pass through the same review triggers, so they can be compared like for like with `make eval-e2e`.

If a provider fails, the workflow does not stop and does not guess: it asks staff to enter the lines by hand.

## 8. Running it

```bash
cp .env.example .env      # set passwords and SESSION_SECRET
make up                   # web on http://localhost:3100, API on :8100
make test                 # all tests
make eval                 # screening-only evaluation
```

Hosted: `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build` adds Caddy with automatic HTTPS. The header comment in `docker-compose.prod.yml` lists the required settings; [OPERATIONS.md](OPERATIONS.md) covers workers, production checks, backups and health checks.

## 9. Known limits

- **Several workers are supported,** with database locks and `LISTEN/NOTIFY`; several API containers also need shared storage for uploaded images. See [OPERATIONS.md](OPERATIONS.md).
- **Prototype authentication.** Two seeded demo accounts and a signed cookie. Enough to show role separation and attribute audit entries.
- **Provisional clinical values.** Severities for allergy and duplicate rules, the aspirin cut-off and the derived rules live in `data/rules/engine_policy.csv` and await sign-off. See [DATA_CONTRACTS.md](DATA_CONTRACTS.md) §6.
- **Fixtures, not the gold set.** Patients, test cases and prescription images under `data/fixtures/` are engineering placeholders.
- **Conditions and doses are a drafted first set.** The condition rules (`contraindications.csv`) and the adult dose limits (`dose_limits.csv`) cover the 50 catalogue medicines, were drafted by engineering from label and formulary text, and are all `provisional` until a clinical advisor signs them off. Weight-based and renal dosing, weekly medicines (methotrexate) and doses for "as directed" are not checked.
- **Out of scope:** weight-based and renal dose adjustment; an informational severity tier; OCR hybrid; openFDA lookups during screening (findings cite the entry's `source` text; openFDA is read only as evidence for suggested entries); POS integration.
