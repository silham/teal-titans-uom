"""Dose and frequency rules (data/rules/dose_limits.csv + engine_policy.csv).

Each limit is an adult maximum for one ingredient: a single dose, a day's total, or both. The day's total
counts the new prescription and the patient's current medicines that contain the ingredient, because the
patient takes both. What cannot be worked out is reported for review, never guessed.

Ingredients with a combined-product rule in the duplicate checks (paracetamol) are not totalled again when
two or more lines contain them: that finding already reports the total.
"""

from __future__ import annotations

from ..contracts.finding import Finding
from ..contracts.medication import ReconciledMedication
from ..contracts.patient import PatientContext
from ..kb.loader import DoseLimit, KnowledgeBase, norm
from .common import Lines, daily_mg, describe, keys, line_evidence, rule_evidence, single_mg

_PAEDIATRIC_FORMS = frozenset({"syrup", "suspension", "drops", "solution"})


def _form(med: ReconciledMedication, kb: KnowledgeBase) -> str:
    drug = kb.drugs.get(med.catalogue_id or "")
    return norm(drug.form) if drug else ""


def _stated(med: ReconciledMedication) -> bool:
    """Whether the line gives any directions at all. A line with none is already sent back for confirmation
    when the prescription is read, so it is not reported again here."""
    d = med.directions
    return d.dose_amount is not None or d.per_day is not None or d.as_needed


def _finding(kb: KnowledgeBase, policy_id: str, limit: DoseLimit, meds: list[ReconciledMedication], what: str,
             why: str, lines: Lines, uncertainty: list[str] | None = None) -> Finding:
    policy = kb.policy(policy_id)
    return Finding(
        finding_id="",
        type="dose",
        types=["dose"],
        disposition=policy.disposition,  # type: ignore[arg-type]
        severity=policy.severity,  # type: ignore[arg-type]
        rule_refs=[policy_id, limit.limit_id],
        subjects=sorted({m.label for m in meds}),
        item_ids=[m.item_id for m in meds],
        what=what,
        why=why,
        action=policy.recommended_action,
        sources=[limit.source],
        evidence=[rule_evidence(limit.limit_id, f"{limit.ingredient}: {policy.description}"),
                  *[line_evidence(m, lines) for m in meds]],
        uncertainty=uncertainty or [],
        kb_version=kb.version,
    )


def check_doses(meds: list[ReconciledMedication], patient: PatientContext, kb: KnowledgeBase, lines: Lines) -> list[Finding]:
    findings: list[Finding] = []
    totalled_elsewhere = {norm(p.key.partition(":")[2]) for p in kb.policies.values() if p.kind == "daily_max"}
    age_note = ["Age is not recorded; the adult limit was used."] if patient.age is None else []

    for limit in kb.dose_limits:
        key = limit.ingredient_key
        containing = [m for m in meds if key in keys(m) and (limit.form is None or _form(m, kb) == limit.form)]
        new = [m for m in containing if m.origin == "new"]
        if not new:
            continue

        # The adult limit may not apply to this patient.
        young = patient.age is not None and patient.age < limit.min_age
        gated = [m for m in new if young or (patient.age is None and _form(m, kb) in _PAEDIATRIC_FORMS)]
        for med in gated:
            reason = (f"patient is {patient.age}, younger than the age the adult limit for {limit.ingredient} "
                      f"applies from ({limit.min_age})" if young
                      else f"{describe(med)} is a children's product and the patient's age is not recorded")
            findings.append(_finding(kb, "DOSE901", limit, [med], f"Dose check: {reason}",
                                     kb.policy("DOSE901").description, lines))
        if young:
            continue
        ready = [m for m in new if m not in gated]
        if not ready:
            continue
        counted = [m for m in containing if m not in gated]
        unit = f"mg of {limit.ingredient}"

        if limit.max_single_mg is not None:
            for med in ready:
                amount = single_mg(med, key)
                if amount is not None and amount > limit.max_single_mg:
                    findings.append(_finding(
                        kb, "DOSE01", limit, [med],
                        f"Dose above the maximum: {describe(med)} gives {amount:g} {unit} in one dose "
                        f"(limit {limit.max_single_mg:g} mg)",
                        kb.policy("DOSE01").description, lines, list(age_note)))

        if limit.max_daily_mg is None:
            continue
        if key in totalled_elsewhere and len(counted) >= 2:
            continue  # the duplicate finding reports this total
        amounts = {m.item_id: daily_mg(m, key) for m in counted}
        known = [m for m in counted if amounts[m.item_id] is not None]
        total = sum(amounts[m.item_id] or 0.0 for m in known)
        unknown = [m for m in counted if amounts[m.item_id] is None]
        if total > limit.max_daily_mg:
            notes = list(age_note)
            if unknown:
                notes.append(f"{len(unknown)} other medicine(s) containing {limit.ingredient} have no daily amount "
                             "that can be calculated; the true total may be higher.")
            findings.append(_finding(
                kb, "DOSE02", limit, known,
                f"Daily dose above the maximum: estimated {total:g} mg/day of {limit.ingredient} "
                f"(limit {limit.max_daily_mg:g} mg/day) from " + ", ".join(describe(m) for m in known),
                kb.policy("DOSE02").description, lines, notes))
            continue
        cannot = [m for m in ready if amounts[m.item_id] is None and _stated(m)]
        for med in cannot:
            findings.append(_finding(
                kb, "DOSE900", limit, [med],
                f"Dose check: the daily amount of {limit.ingredient} in {describe(med)} could not be worked out "
                f"from the directions (limit {limit.max_daily_mg:g} mg/day)",
                kb.policy("DOSE900").description, lines))
    return findings
