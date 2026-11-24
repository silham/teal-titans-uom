# PharmaLens — Agentic AI Prescription Safety Assistant

**Team Teal Titans · University of Moratuwa, Sri Lanka**
Innodata AI Catalyst '26 — Competition proposal, November 2026

PharmaLens is a pharmacist-in-the-loop intelligence layer that identifies potential medication risks **before dispensing**. It reads a prescription, reconciles drug names, checks patient context, screens for risks using deterministic clinical rules, and presents prioritized, evidence-linked alerts for a pharmacist to review.

> PharmaLens is an evaluation-ready hackathon prototype, **not** a production clinical system. AI never dispenses, substitutes, or approves anything — the pharmacist always makes the final decision.

## What it does

1. **Understand prescriptions** — extract medication details from an image or typed entry; humans confirm uncertain text.
2. **Detect medication risks** — drug–drug interactions, drug–allergy conflicts, duplicate ingredients, and missing context.
3. **Support safer dispensing** — prioritized alerts with cited evidence, uncertainty indicators, and an audit trail.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | Next.js pharmacist dashboard + prescription upload |
| Backend | Python / FastAPI |
| Orchestration | LangGraph multi-agent workflow |
| Data | PostgreSQL (synthetic patients, drug catalogue, findings, audit logs) |
| AI | Document vision + structured extraction |
| Safety engine | Deterministic rules over curated, pharmacist-reviewed reference data |

## Repository layout

```
.
├── project/
│   ├── main.py              # application entry point (placeholder)
│   └── requirements.txt     # Python dependencies (placeholder)
├── README.md
└── docs/
    ├── Proposal.docx        # full project proposal
    ├── TEAM_PLAN.md         # team task split: planning, research, data gathering
    ├── Workflow.md          # pharmacist workflow & agent architecture
    └── PROJECT_DETAILS.md   # scope, delivery plan, evaluation, safety
```

## Documentation

- [Workflow](docs/Workflow.md) — the five-stage workflow and the agents behind it
- [Project details](docs/PROJECT_DETAILS.md) — problem, objectives, implementation, evaluation, safety boundaries
- [Team plan](docs/TEAM_PLAN.md) — who owns which planning, research and data-gathering tasks
- [Proposal](docs/Proposal.docx) — the original competition proposal

## Status

Early stage — `project/` contains placeholders only.
