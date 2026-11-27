"""AI triage of open alerts: ranks them and writes a short summary for the administrator.

It is advisory. It runs after the rules have raised alerts and paused anyone they pause, it has no tools, and
nothing it returns changes an alert's status, severity or a pause. What it is sent is built from an allowlist:
rule codes, subject kinds, severities, counts, ratios and hours, with each alert and subject replaced by an
alias. No names, emails, NICs, ids, notes or record content are sent.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from ..config import Settings
from ..store import monitoring as store
from ..store.db import Database

log = logging.getLogger("pharmalens.monitoring")

Suggestion = Literal["review_now", "review_soon", "likely_benign"]


class CaseFacts(BaseModel):
    """One open alert as the model sees it."""
    case: str                       # an alias, e.g. "case-3"
    subject: str                    # an alias shared by alerts about the same subject, e.g. "member-1"
    rule: str
    subject_kind: Literal["member", "organisation", "patient", "admin"]
    severity: Literal["low", "medium", "high"]
    access_paused: bool
    hours_counted: int
    hours_since_raised: int
    metrics: dict[str, int | float]


class TriageInput(BaseModel):
    rules: dict[str, str]           # rule code -> what it counts
    cases: list[CaseFacts]


class CaseTriage(BaseModel):
    # No bounds in the schema (not every provider's structured output supports them); they are applied when
    # the result is stored, so one long summary does not void the whole batch.
    case: str
    priority: int = Field(description="1 = look first, 5 = look last")
    suggestion: Suggestion
    summary: str = Field(description="What the counts show, in one or two plain sentences.")


class TriageOutput(BaseModel):
    cases: list[CaseTriage]


SYSTEM_PROMPT = """You help a platform administrator decide which monitoring alerts to look at first.
Each case is an alert raised by a fixed rule over activity counts in a health records system used by pharmacies
and clinics in Sri Lanka. You see only counts and the rule that raised each alert; subjects are aliases.
For every case give: a priority from 1 (look first) to 5, a suggestion (review_now, review_soon or likely_benign),
and a summary of one or two plain sentences saying what the counts show and what an administrator should check.
Do not guess identities or invent facts that are not in the counts. Cases about the same subject alias are related;
say so when it matters. You decide nothing: the administrator reviews every case, whatever you say."""


class TriageProvider(ABC):
    name = "base"
    model = ""

    @abstractmethod
    async def triage(self, facts: TriageInput) -> TriageOutput: ...


class MockTriage(TriageProvider):
    """Deterministic and offline: orders by severity, pause and size; the default."""
    name = "mock"

    async def triage(self, facts: TriageInput) -> TriageOutput:
        weight = {"high": 0, "medium": 1, "low": 2}
        ordered = sorted(facts.cases, key=lambda c: (weight[c.severity], not c.access_paused,
                                                     -max([v for v in c.metrics.values()] or [0])))
        cases = []
        for rank, case in enumerate(ordered):
            counts = ", ".join(f"{k.replace('_', ' ')} {round(v * 100)}%" if k.endswith("_rate") or k.startswith("share_")
                               else f"{k.replace('_', ' ')} {v}" for k, v in case.metrics.items())
            related = sum(1 for c in facts.cases if c.subject == case.subject) - 1
            priority = 1 if case.access_paused else min(5, 2 + weight[case.severity] + (rank > 5))
            cases.append(CaseTriage(
                case=case.case, priority=priority,
                suggestion="review_now" if case.severity == "high" else
                           "review_soon" if case.severity == "medium" else "likely_benign",
                summary=(f"{facts.rules.get(case.rule, case.rule)} Counts: {counts}."
                         + (f" {related} other open alert(s) concern the same {case.subject_kind}." if related else ""))[:400]))
        return TriageOutput(cases=cases)


class AnthropicTriage(TriageProvider):
    name = "anthropic"

    def __init__(self, model: str, api_key: str = "") -> None:
        import anthropic

        if not model:
            raise ValueError("ANTHROPIC_MODEL is not set.")
        self.model = model
        self._client = anthropic.AsyncAnthropic(api_key=api_key) if api_key else anthropic.AsyncAnthropic()

    async def triage(self, facts: TriageInput) -> TriageOutput:
        response = await self._client.messages.parse(
            model=self.model, max_tokens=4000, system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": facts.model_dump_json()}],
            output_format=TriageOutput)
        if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
            raise ValueError("no structured triage returned")
        return response.parsed_output


class OpenAITriage(TriageProvider):
    name = "openai"

    def __init__(self, model: str, api_key: str = "") -> None:
        import openai

        if not model or not api_key:
            raise ValueError("OPENAI_MODEL and OPENAI_API_KEY must be set.")
        self.model = model
        self._client = openai.AsyncOpenAI(api_key=api_key)

    async def triage(self, facts: TriageInput) -> TriageOutput:
        response = await self._client.responses.parse(
            model=self.model, input=[{"role": "system", "content": SYSTEM_PROMPT},
                                     {"role": "user", "content": facts.model_dump_json()}],
            text_format=TriageOutput, max_output_tokens=4000, store=False)
        if response.output_parsed is None:
            raise ValueError("no structured triage returned")
        return response.output_parsed


def get_triage_provider(settings: Settings) -> TriageProvider | None:
    """Chosen by MONITOR_TRIAGE_PROVIDER, separately from the prescription reader: mock (default), anthropic,
    openai, or off."""
    name = settings.monitor_triage_provider.strip().lower()
    if name in ("", "off", "none"):
        return None
    if name == "mock":
        return MockTriage()
    if name == "anthropic":
        return AnthropicTriage(settings.anthropic_model, settings.anthropic_api_key)
    if name == "openai":
        return OpenAITriage(settings.openai_model, settings.openai_api_key)
    raise ValueError(f"Unknown MONITOR_TRIAGE_PROVIDER {settings.monitor_triage_provider!r}")


def build_input(alerts: list[dict], rule_text: dict[str, str], now: datetime,
                paused_alerts: set[str]) -> tuple[TriageInput, dict[str, str]]:
    """The allowlisted facts, and the alias -> alert id map that never leaves this process."""
    subjects: dict[str, str] = {}
    per_kind: dict[str, int] = {}
    aliases: dict[str, str] = {}
    cases = []
    for number, alert in enumerate(alerts, start=1):
        kind = alert["subject_kind"]
        if alert["subject_key"] not in subjects:
            per_kind[kind] = per_kind.get(kind, 0) + 1
            subjects[alert["subject_key"]] = f"{kind}-{per_kind[kind]}"
        subject_alias = subjects[alert["subject_key"]]
        alias = f"case-{number}"
        aliases[alias] = alert["alert_id"]
        metrics = {str(k): v for k, v in (alert["metrics"] or {}).items()
                   if isinstance(v, (int, float)) and not isinstance(v, bool)}
        cases.append(CaseFacts(
            case=alias, subject=subject_alias, rule=alert["rule"], subject_kind=kind, severity=alert["severity"],
            access_paused=alert["alert_id"] in paused_alerts,
            hours_counted=max(0, int((alert["window_end"] - alert["window_start"]).total_seconds() // 3600)),
            hours_since_raised=max(0, int((now - alert["raised_at"]).total_seconds() // 3600)),
            metrics=metrics))
    used = {c.rule for c in cases}
    return TriageInput(rules={k: v for k, v in rule_text.items() if k in used}, cases=cases), aliases


async def triage_open_alerts(db: Database, provider: TriageProvider | None, rule_text: dict[str, str]) -> int:
    """Rank and summarise the open alerts. Returns how many were triaged; never raises."""
    if provider is None:
        return 0
    try:
        alerts = await store.open_alerts(db)
        if not alerts:
            return 0
        paused = {row["alert_id"] for row in await db.fetch_all(
            "SELECT alert_id FROM access_pauses WHERE lifted_at IS NULL AND alert_id IS NOT NULL")}
        now = datetime.now(timezone.utc)
        facts, aliases = build_input(alerts, rule_text, now, paused)
        output = TriageOutput.model_validate(await provider.triage(facts))
        done = 0
        for case in output.cases:
            alert_id = aliases.get(case.case)
            if alert_id is None:
                continue  # a case the model made up
            await store.set_triage(db, alert_id, {
                "priority": min(5, max(1, case.priority)), "suggestion": case.suggestion,
                "summary": case.summary.strip()[:400],
                "provider": provider.name, "model": provider.model, "at": now.isoformat()})
            done += 1
        return done
    except (ValidationError, ValueError, TypeError) as exc:
        log.warning("monitoring triage returned something unusable: %s", exc)
    except Exception:  # a provider outage must never affect monitoring
        log.exception("monitoring triage failed")
    return 0
