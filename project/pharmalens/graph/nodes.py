"""Graph nodes.

Rules for this file:
  - The two `await_*` nodes contain nothing but `interrupt(...)`, because LangGraph
    re-runs a node from its first line when it resumes.
  - Everything a node writes is an idempotent upsert, so a re-run after a crash is safe.
  - Graph state holds plain JSON only.
"""

from __future__ import annotations

import operator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langgraph.config import get_stream_writer
from langgraph.types import interrupt

from .. import access
from ..config import Settings
from ..contracts.audit import AuditEvent
from ..contracts.extraction import ExtractedField, ExtractedItem, ExtractionOutput
from ..contracts.medication import ReconciledMedication
from ..contracts.patient import PatientContext
from ..extraction.base import ProviderError, get_provider
from ..extraction.review_triggers import ALL_FIELDS, apply_review_triggers, flagged_fields, needs_confirmation
from ..kb.loader import KnowledgeBase
from ..notify import patients as patient_notice
from ..pipeline import reconcile_all, run_screening
from ..store import erx as erx_store
from ..store import identity, repo
from ..store.db import Database
from .payloads import ConfirmationPayload, DecisionPayload, is_high_risk, validate_decision

SYSTEM = {"id": "system", "role": "system"}


class RxState(TypedDict, total=False):
    prescription_id: str
    patient_id: str | None  # None: the patient is not identified (no consent, or not registered)
    organisation_id: str
    actor: dict[str, str]  # who started the review; patient reads are made on their behalf
    consent_grant_id: str | None
    patient_snapshot: dict[str, Any]  # what the consent check returned; see pharmalens.access
    entry_mode: str
    e_prescription_id: str | None  # the review started from this e-prescription
    extraction: dict[str, Any]
    context_requests: list[dict[str, Any]]
    needs_confirmation: bool
    reconfirm_reason: str | None
    confirmation: dict[str, Any]
    confirm_rounds: int
    changed_name_lines: list[int]
    medications: list[dict[str, Any]]
    screening: dict[str, Any]
    decision: dict[str, Any]
    trace: Annotated[list[dict[str, Any]], operator.add]


@dataclass
class Runtime:
    db: Database
    kb: KnowledgeBase
    settings: Settings
    notifier: Any = None  # tells the patient when their record changes


def _step(agent: str, tool: str, summary: str) -> dict[str, Any]:
    entry = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "agent": agent,
        "tool": tool,
        "summary": summary,
    }
    try:
        get_stream_writer()({"type": "step", **entry})
    except Exception:  # no stream attached (e.g. a direct invoke in a test)
        pass
    return entry


def build_nodes(rt: Runtime) -> dict[str, Any]:
    db = rt.db  # rt.kb is read when a node runs: an approved knowledge-base entry replaces it

    async def organisation_of(state: RxState) -> str:
        if state.get("organisation_id"):
            return state["organisation_id"]
        row = await repo.get_prescription(db, state["prescription_id"])  # runs started before organisations existed
        assert row is not None and row["organisation_id"], "prescription has no organisation"
        return row["organisation_id"]

    async def read_patient(state: RxState) -> access.Access:
        return await access.read_patient(
            db, state.get("actor") or SYSTEM, state.get("patient_id"),
            organisation_id=await organisation_of(state), purpose="dispense",
            grant_id=state.get("consent_grant_id"), prescription_id=state["prescription_id"],
        )

    def context_from(snapshot: dict[str, Any]) -> PatientContext:
        return PatientContext.model_validate({k: v for k, v in snapshot.items() if k in PatientContext.model_fields})

    async def patient_of(state: RxState) -> PatientContext:
        snapshot = state.get("patient_snapshot")
        if snapshot is None:  # a run paused before snapshots existed
            snapshot = (await read_patient(state)).snapshot()
        return context_from(snapshot)

    def dispensed_items(state: RxState) -> list[dict[str, Any]]:
        """The confirmed lines as given out, with what Medication Identity worked out about each."""
        extraction = ExtractionOutput.model_validate(state["extraction"])
        meds = {int(m["item_id"].split(":")[1]): ReconciledMedication.model_validate(m)
                for m in state.get("medications", []) if m.get("origin") == "new"}
        items = []
        for line in extraction.items:
            med = meds.get(line.line_no)
            items.append({
                "line_no": line.line_no,
                "name": line.drug_name.text or (med.name_as_read if med else None),
                "catalogue_id": med.catalogue_id if med else None,
                "ingredients": med.subject if med else None,
                "strength": line.strength.text or (med.strength_text if med else None),
                "dose": line.dose.text, "frequency": line.frequency.text, "duration": line.duration.text,
                "duration_days": med.directions.duration_days if med else None,
                "as_needed": bool(med.directions.as_needed) if med else bool(line.as_needed.value),
            })
        return items

    async def audit(state: RxState, actor: dict[str, str], action: str, **extra: Any) -> None:
        await repo.audit(
            db,
            AuditEvent(actor_id=actor["id"], actor_role=actor["role"], action=action,
                       prescription_id=state["prescription_id"], kb_version=rt.kb.version,
                       organisation_id=actor.get("organisation_id") or state.get("organisation_id"),
                       patient_id=state.get("patient_id"), **extra),
        )

    async def save_extraction(pid: str, extraction: ExtractionOutput, *, confirmed: bool) -> None:
        await repo.update_prescription(db, pid, extraction=extraction.model_dump(mode="json"))
        await repo.replace_items(
            db, pid,
            [
                {"line_no": item.line_no, "extracted": item.model_dump(mode="json"),
                 "confirmed": item.model_dump(mode="json") if confirmed else None, "bbox": item.bbox}
                for item in extraction.items
            ],
            keep_extracted=confirmed,
        )

    # --- 1 Capture: Prescription Understanding -------------------------------------
    async def extract(state: RxState) -> dict[str, Any]:
        kb = rt.kb
        pid = state["prescription_id"]
        trace: list[dict[str, Any]] = []
        if state["entry_mode"] == "typed":
            extraction = ExtractionOutput.model_validate(state["extraction"])
            source = "signed by the prescriber (e-prescription)" if state.get("e_prescription_id") else "typed by staff"
            trace.append(_step("Prescription Understanding", "read_typed_entry",
                               f"{len(extraction.items)} line(s) {source}"))
        else:
            row = await repo.get_prescription(db, pid)
            assert row is not None
            image = Path(row["image_path"]).read_bytes()
            try:
                provider = get_provider(rt.settings)
                extraction = await provider.extract(
                    image=image, media_type=row["image_media_type"], width=row["image_width"],
                    height=row["image_height"], prescription_id=pid,
                    source_image=Path(row["image_path"]).name, kb=kb,
                )
                trace.append(_step("Prescription Understanding", f"extract_image[{provider.name}]",
                                   f"{len(extraction.items)} line(s) read from the image"))
            except ProviderError as exc:
                # Never guess: fall back to manual entry at the confirmation step.
                extraction = ExtractionOutput(
                    prescription_id=pid, source_image=Path(row["image_path"]).name,
                    unreadable_regions=[f"Automatic reading failed: {exc} Enter the medication lines by hand."],
                )
                trace.append(_step("Prescription Understanding", "extract_image",
                                   f"automatic reading failed ({exc}); manual entry requested"))
        extraction = apply_review_triggers(extraction, kb, state["entry_mode"])
        flagged = flagged_fields(extraction)
        trace.append(_step("Prescription Understanding", "apply_review_triggers",
                           f"{len(flagged)} field(s) need human confirmation"))
        await save_extraction(pid, extraction, confirmed=False)
        await repo.mark_timing(db, pid, "extraction_done")
        await audit(state, SYSTEM, "extraction.completed",
                    after={"lines": len(extraction.items), "fields_flagged": len(flagged)})
        return {"extraction": extraction.model_dump(mode="json"), "trace": trace}

    # --- 2 Reconcile (first pass): Medication Identity ----------------------------
    async def reconcile_prelim(state: RxState) -> dict[str, Any]:
        kb = rt.kb
        extraction = ExtractionOutput.model_validate(state["extraction"])
        meds, _ = reconcile_all(extraction, access.unknown_context(state.get("patient_id")), kb)
        await repo.set_reconciled(
            db, state["prescription_id"],
            {int(m.item_id.split(":")[1]): m.model_dump(mode="json") for m in meds},
        )
        exact = sum(1 for m in meds if m.match == "exact")
        return {"trace": [_step("Medication Identity", "search_catalogue",
                                f"{exact} of {len(meds)} line(s) matched the verified catalogue exactly")]}

    # --- 3 Contextualize: Patient Context ------------------------------------------
    async def contextualize(state: RxState) -> dict[str, Any]:
        result = await read_patient(state)
        patient = result.context
        snapshot = result.snapshot()
        await repo.update_prescription(db, state["prescription_id"], patient_snapshot=snapshot)
        requests: list[dict[str, Any]] = []
        if patient.allergies is None:
            requests.append({"key": "allergies",
                             "question": "Allergy status is not recorded. Ask the patient about drug allergies."})
        if patient.active_medications is None:
            requests.append({"key": "active_medications",
                             "question": "Current medicines are not recorded. Ask the patient what they take."})
        await repo.update_prescription(db, state["prescription_id"], context_requests=requests)
        if result.status == "granted":
            known = (f"{len(patient.allergies or [])} allergy record(s), "
                     f"{len(patient.active_medications or [])} current medicine(s) under consent")
        elif result.status == "no_consent":
            known = "no consent in force for this pharmacy; the record was not read"
        elif result.status == "paused":
            known = "this member's access to patient records is paused for review; the record was not read"
        else:
            known = "patient not identified; no record was read"
        summary = known if not requests else f"{known}; missing: {', '.join(r['key'] for r in requests)}"
        return {"context_requests": requests, "patient_snapshot": snapshot,
                "consent_grant_id": result.grant_id or state.get("consent_grant_id"),
                "trace": [_step("Patient Context", "get_patient_context", summary)]}

    # --- Review Orchestrator: is a staff confirmation needed? -----------------------
    async def prepare_confirmation(state: RxState) -> dict[str, Any]:
        pid = state["prescription_id"]
        extraction = ExtractionOutput.model_validate(state["extraction"])
        needed = bool(state.get("reconfirm_reason")) or needs_confirmation(
            extraction, state["entry_mode"], state.get("context_requests", [])
        )
        trace = [_step("Review Orchestrator", "route",
                       "staff confirmation required" if needed else "nothing uncertain; confirmation skipped")]
        if needed:
            await repo.update_prescription(db, pid, status="awaiting_confirmation",
                                           confirmation_note=state.get("reconfirm_reason"), trace=state.get("trace", []) + trace)
            await repo.mark_timing(db, pid, "confirmation_requested")
            await audit(state, SYSTEM, "confirmation.requested",
                        note=state.get("reconfirm_reason"),
                        after={"fields_flagged": len(flagged_fields(extraction)),
                               "context_requests": [r["key"] for r in state.get("context_requests", [])]})
        else:
            await repo.update_prescription(db, pid, status="screening")
        return {"needs_confirmation": needed, "trace": trace}

    # --- Human pause 1 -----------------------------------------------------------
    async def await_confirmation(state: RxState) -> dict[str, Any]:
        payload = interrupt({"kind": "confirmation", "prescription_id": state["prescription_id"]})
        return {"confirmation": payload}

    async def apply_confirmation(state: RxState) -> dict[str, Any]:
        pid = state["prescription_id"]
        raw = dict(state["confirmation"])
        actor = raw.pop("_actor")
        payload = ConfirmationPayload.model_validate(raw)
        previous = ExtractionOutput.model_validate(state["extraction"])
        old_lines = {item.line_no: item for item in previous.items}
        changed_names: list[int] = []
        corrections = 0

        new_items: list[ExtractedItem] = []
        for confirmed in sorted(payload.items, key=lambda i: i.line_no):
            old = old_lines.get(confirmed.line_no)
            fields: dict[str, ExtractedField] = {}
            for name in ALL_FIELDS:
                old_field: ExtractedField | None = getattr(old, name) if old else None
                if name not in confirmed.model_fields_set and old_field is not None:
                    # Not shown to or sent by the person confirming: leave it exactly as read.
                    fields[name] = old_field
                    continue
                value = getattr(confirmed, name)
                value = value.strip() if isinstance(value, str) and value.strip() else None
                before = old_field.text if old_field else None
                if value != before:
                    corrections += 1
                    if name == "drug_name":
                        changed_names.append(confirmed.line_no)
                    await audit(state, actor, "extraction.corrected" if old else "extraction.line_added",
                                entity=f"item:rx:{confirmed.line_no}.{name}",
                                before={"value": before, "raw_text": old_field.raw_text if old_field else None},
                                after={"value": value})
                # The human-confirmed value replaces the reading; the original characters are kept.
                fields[name] = ExtractedField(
                    value=value,
                    raw_text=old_field.raw_text if old_field and old_field.raw_text else value,
                    confidence="high",
                )
            new_items.append(
                ExtractedItem(
                    line_no=confirmed.line_no,
                    as_needed=(old.as_needed if old and "as_needed" not in confirmed.model_fields_set
                               else ExtractedField(value=confirmed.as_needed)),
                    bbox=old.bbox if old else None, **fields)
            )
        for line_no in sorted(set(old_lines) - {i.line_no for i in payload.items}):
            corrections += 1
            await audit(state, actor, "extraction.line_removed", entity=f"item:rx:{line_no}",
                        before={"drug_name": old_lines[line_no].drug_name.text})

        extraction = previous.model_copy(update={"items": new_items})
        await save_extraction(pid, extraction, confirmed=True)

        snapshot = dict(state.get("patient_snapshot") or (await read_patient(state)).snapshot())
        reported: dict[str, Any] = {}
        if payload.allergies is not None:
            reported["allergies"] = payload.allergies
        if payload.active_medications is not None:
            reported["active_medications"] = payload.active_medications
        added: list[str] = []
        added_kinds: list[str] = []
        for key, values in reported.items():
            kind = "allergy" if key == "allergies" else "medication"
            bodies = [v.model_dump(mode="json") for v in values]
            said = {access.same_item(kind, b) for b in bodies}
            recorded = snapshot.get(key)  # None: not known, or not shared with this pharmacy
            # The review uses the record and what the patient said together: a counter report never hides
            # something the record lists.
            merged = list(recorded or [])
            seen = {access.same_item(kind, item) for item in merged}
            merged += [b for b in bodies if access.same_item(kind, b) not in seen]
            snapshot[key] = merged
            not_mentioned = [item for item in recorded or [] if access.same_item(kind, item) not in said]
            # With consent covering this part of the record, what is new is added to it (never removed);
            # otherwise it is used for this review only.
            stored: list[str] | None = None
            if snapshot.get("access") == "granted" and state.get("patient_id"):
                try:
                    stored = await access.record_counter_report(
                        db, actor, state["patient_id"], key, values, organisation_id=await organisation_of(state),
                        prescription_id=pid)
                except access.AccessDenied:
                    stored = None
            added += stored or []
            added_kinds += [kind] * len(stored or [])
            notes = ["Reported by the patient at the counter; "
                     + ("new items added to the record." if stored is not None else "used for this review only.")]
            if not_mentioned:
                notes.append(f"The record lists {len(not_mentioned)} item(s) the patient did not mention; "
                             "they were kept for this review.")
            await audit(state, actor, f"patient.{key}_reported", entity=f"prescription:{pid}", note=" ".join(notes),
                        after={key: [b.get("substance") or b.get("name") for b in bodies],
                               "added_to_record": len(stored or []), "not_mentioned": len(not_mentioned)})
        if added:
            refreshed = await read_patient(state)
            snapshot = {**refreshed.snapshot(), **{k: snapshot[k] for k in reported}}
            org_name = await patient_notice.organisation_name(db, await organisation_of(state))
            await patient_notice.tell_patient(
                db, rt.notifier, state.get("patient_id"), f"{org_name} added to your health record",
                f"{org_name} added {patient_notice.describe_kinds(added_kinds)} to your health record, "
                "from what you told them at the counter.")
        if reported or not state.get("patient_snapshot"):
            await repo.update_prescription(db, pid, patient_snapshot=snapshot)

        await audit(state, actor, "extraction.confirmed", note=payload.note,
                    after={"lines": len(new_items), "corrections": corrections})
        await repo.update_prescription(db, pid, status="screening", confirmation_note=None)
        await repo.mark_timing(db, pid, "confirmed")
        return {
            "extraction": extraction.model_dump(mode="json"),
            "patient_snapshot": snapshot,
            "confirm_rounds": state.get("confirm_rounds", 0) + 1,
            "changed_name_lines": changed_names,
            "reconfirm_reason": None,
            "trace": [_step("Review Orchestrator", "apply_confirmation",
                            f"{actor['id']} confirmed {len(new_items)} line(s) with {corrections} correction(s)")],
        }

    # --- 2 Reconcile (final): Medication Identity -----------------------------------
    async def reconcile(state: RxState) -> dict[str, Any]:
        kb = rt.kb
        pid = state["prescription_id"]
        extraction = ExtractionOutput.model_validate(state["extraction"])
        patient = await patient_of(state)
        meds, _ = reconcile_all(extraction, patient, kb)
        await repo.set_reconciled(
            db, pid,
            {int(m.item_id.split(":")[1]): m.model_dump(mode="json") for m in meds if m.origin == "new"},
        )
        new_meds = [m for m in meds if m.origin == "new"]
        unresolved = [m for m in new_meds if m.match != "exact"]
        trace = [_step("Medication Identity", "reconcile",
                       f"{len(new_meds) - len(unresolved)} of {len(new_meds)} prescribed line(s) identified; "
                       f"{sum(1 for m in meds if m.origin == 'active')} current medicine(s) loaded")]
        update: dict[str, Any] = {"medications": [m.model_dump(mode="json") for m in meds]}

        # A name that staff just corrected still does not resolve: ask once more, then stop asking.
        corrected_but_unresolved = [
            m for m in unresolved if int(m.item_id.split(":")[1]) in state.get("changed_name_lines", [])
        ]
        if corrected_but_unresolved and state.get("confirm_rounds", 0) == 1:
            names = ", ".join(f"'{m.name_as_read}'" for m in corrected_but_unresolved)
            reason = (f"The corrected name {names} is still not in the verified catalogue. "
                      "Pick a catalogue entry, or confirm again to send it to the pharmacist as unidentified.")
            flagged = apply_review_triggers(extraction, kb, "typed")
            await save_extraction(pid, flagged, confirmed=True)
            await repo.set_reconciled(
                db, pid,
                {int(m.item_id.split(":")[1]): m.model_dump(mode="json") for m in meds if m.origin == "new"},
            )
            update.update(extraction=flagged.model_dump(mode="json"), reconfirm_reason=reason)
            trace.append(_step("Review Orchestrator", "route", "corrected name unresolved; asking staff once more"))
        update["trace"] = trace
        return update

    # --- 4 Screen: Clinical Evidence ---------------------------------------------
    async def screen(state: RxState) -> dict[str, Any]:
        kb = rt.kb
        pid = state["prescription_id"]
        extraction = ExtractionOutput.model_validate(state["extraction"])
        patient = await patient_of(state)
        result = run_screening(extraction, patient, kb)
        screening = result.screening
        await repo.replace_findings(db, pid, screening.findings)
        await repo.update_prescription(
            db, pid, outcome=screening.outcome, kb_version=kb.version,
            medications=[m.model_dump(mode="json") for m in result.medications],
        )
        alerts = sum(1 for f in screening.findings if f.disposition == "alert")
        reviews = len(screening.findings) - alerts
        return {
            "screening": screening.model_dump(mode="json"),
            "medications": [m.model_dump(mode="json") for m in result.medications],
            "trace": [_step("Clinical Evidence", "screen_rules",
                            f"{len(kb.interactions)} interaction, {len(kb.allergy_classes)} allergy and "
                            f"{len(kb.duplicates)} duplicate rules applied: {alerts} alert(s), "
                            f"{reviews} item(s) requiring review")],
        }

    # --- 5 Review: Review Orchestrator ----------------------------------------------
    async def prepare_review(state: RxState) -> dict[str, Any]:
        pid = state["prescription_id"]
        outcome = state["screening"]["outcome"]
        trace = [_step("Review Orchestrator", "prepare_review",
                       f"outcome '{outcome}'; routed to the pharmacist for a decision")]
        await repo.update_prescription(db, pid, status="awaiting_decision", trace=state.get("trace", []) + trace)
        await repo.mark_timing(db, pid, "findings_ready")
        await audit(state, SYSTEM, "review.requested",
                    after={"outcome": outcome, "findings": len(state["screening"]["findings"])})
        return {"trace": trace}

    # --- Human pause 2 -----------------------------------------------------------
    async def await_decision(state: RxState) -> dict[str, Any]:
        payload = interrupt({"kind": "decision", "prescription_id": state["prescription_id"]})
        return {"decision": payload}

    async def report_to_prescriber(state: RxState, actor: dict[str, str], erx_id: str, decision: DecisionPayload,
                                   findings: list[dict[str, Any]]) -> None:
        """What the pharmacist decided, for the doctor who wrote the e-prescription: the action, each finding's
        type and how it was resolved, reason codes and the note. Not the finding text, which can quote the
        patient's record as this pharmacy saw it."""
        overrides = {o.finding_id: o for o in decision.overrides}
        summary = []
        for f in findings:
            resolution = ("escalated" if decision.action == "escalate"
                          else "overridden" if is_high_risk(f) else "acknowledged")
            summary.append({"type": f["type"], "disposition": f["disposition"], "severity": f["severity"],
                            "resolution": resolution,
                            "reason_code": overrides[f["finding_id"]].reason_code
                            if resolution == "overridden" and f["finding_id"] in overrides else None})
        first = await erx_store.record_outcome(
            db, prescription_id=state["prescription_id"], e_prescription_id=erx_id,
            organisation_id=await organisation_of(state), pharmacist_id=actor["id"], action=decision.action,
            note=decision.note, findings=summary)
        if not first:
            return  # a re-run: already reported
        erx = await erx_store.get(db, erx_id)
        doctor = await identity.get_account(db, erx["doctor_id"]) if erx else None
        if rt.notifier is not None and doctor and doctor["status"] == "active":
            pharmacy = await patient_notice.organisation_name(db, await organisation_of(state))
            subject, words = {
                "approve": ("A pharmacy dispensed an e-prescription you wrote", "dispensed"),
                "override": ("A pharmacy dispensed an e-prescription you wrote", "dispensed, after overriding an alert,"),
                "escalate": ("A pharmacy referred an e-prescription back to you", "referred back"),
            }[decision.action]
            # No patient or medicine names in email.
            rt.notifier.email(doctor["email"], subject,
                              f"{pharmacy} {words} an e-prescription you wrote on {erx['issued_at']:%d %B %Y}.\n\n"
                              "Open PharmaLens to see the pharmacist's decision.")
        await audit(state, actor, "erx.outcome_reported", entity=f"erx:{erx_id}", after={"action": decision.action})

    async def finalize(state: RxState) -> dict[str, Any]:
        pid = state["prescription_id"]
        raw = dict(state["decision"])
        actor = raw.pop("_actor")
        decision = DecisionPayload.model_validate(raw)
        findings = await repo.list_findings(db, pid)
        problems = validate_decision(decision, findings)
        if problems or actor["role"] != "pharmacist":
            # The API validates first; reaching this means something bypassed it. Refuse.
            raise RuntimeError("decision rejected: " + "; ".join(problems or ["only a pharmacist can decide"]))
        row = await repo.get_prescription(db, pid)
        erx_id = row["e_prescription_id"] if row else None
        if erx_id and decision.action in ("approve", "override"):
            # The one fill is taken first, atomically: if another review took it, nothing below is recorded.
            # (The API checks before resuming; this closes the gap between that check and now.)
            if not await erx_store.fill(db, erx_id, organisation_id=await organisation_of(state), prescription_id=pid):
                raise RuntimeError("the e-prescription was filled by another review, cancelled or expired before "
                                   "this decision was recorded; escalate instead")

        overrides = {o.finding_id: o for o in decision.overrides}
        for finding in findings:
            fid = finding["finding_id"]
            if decision.action == "escalate":
                await repo.resolve_finding(db, pid, fid, "escalated")
            elif is_high_risk(finding):
                override = overrides[fid]
                await repo.resolve_finding(db, pid, fid, "overridden", override.reason_code, override.note)
                await audit(state, actor, "finding.overridden", entity=f"finding:{fid}",
                            reason_code=override.reason_code, note=override.note,
                            after={"what": finding["what"], "severity": finding["severity"],
                                   "rule_refs": finding["rule_refs"]})
            else:
                await repo.resolve_finding(db, pid, fid, "acknowledged")

        status = {"approve": "approved", "override": "approved_with_override", "escalate": "escalated"}[decision.action]
        record = {
            "action": decision.action,
            "by": actor["id"],
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "note": decision.note,
            "overrides": [o.model_dump() for o in decision.overrides],
        }
        trace = [_step("Review Orchestrator", "record_decision", f"{actor['id']} chose '{decision.action}'")]
        if decision.action in ("approve", "override"):
            # What the pharmacy gives out is kept; with consent it also becomes the patient's current medicines.
            items = dispensed_items(state)
            kept = await access.record_dispense(
                db, actor, prescription_id=pid, organisation_id=await organisation_of(state),
                patient_id=state.get("patient_id"), decision=decision.action, items=items,
                default_days=rt.settings.dispensed_medicine_days)
            if kept["added"]:
                org_name = await patient_notice.organisation_name(db, await organisation_of(state))
                await patient_notice.tell_patient(
                    db, rt.notifier, state.get("patient_id"), f"{org_name} recorded the medicines it gave you",
                    f"{org_name} added {patient_notice.describe_kinds(['medication'] * len(kept['added']))} to your "
                    "health record. Each shows as current until the course ends; you can mark one as no longer "
                    "taken in the app.")
            trace.append(_step("Review Orchestrator", "record_dispense",
                               f"{len(items)} line(s) recorded as dispensed; "
                               + ("added to the patient's current medicines" if kept["added_to_record"]
                                  else "not added to a patient record (no consent covering current medicines)")))
        if erx_id:
            await report_to_prescriber(state, actor, erx_id, decision, findings)
            trace.append(_step("Review Orchestrator", "report_to_prescriber",
                               "decision reported to the prescriber"
                               + ("; the e-prescription is now filled" if decision.action != "escalate"
                                  else "; the e-prescription stays open to fill")))
        await repo.update_prescription(db, pid, status=status, decision=record, trace=state.get("trace", []) + trace)
        await repo.mark_timing(db, pid, "decided")
        await audit(state, actor, f"decision.{decision.action}", note=decision.note,
                    after={"status": status, "outcome": state["screening"]["outcome"],
                           "findings": len(findings), "overrides": len(decision.overrides)})
        return {"trace": trace}

    return {
        "extract": extract,
        "reconcile_prelim": reconcile_prelim,
        "contextualize": contextualize,
        "prepare_confirmation": prepare_confirmation,
        "await_confirmation": await_confirmation,
        "apply_confirmation": apply_confirmation,
        "reconcile": reconcile,
        "screen": screen,
        "prepare_review": prepare_review,
        "await_decision": await_decision,
        "finalize": finalize,
    }
