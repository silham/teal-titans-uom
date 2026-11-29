"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import Shell, { useSession } from "@/components/Shell";
import { OutcomeBadge, StatusPill } from "@/components/Badges";
import ConfirmationForm from "@/components/ConfirmationForm";
import DecisionPanel from "@/components/DecisionPanel";
import FindingCard from "@/components/FindingCard";
import { provenance } from "@/components/RecordEntries";
import PageHead from "@/components/PageHead";
import { PageSkeleton } from "@/components/Skeleton";
import { IconRx } from "@/components/icons";
import { api, formatClock, formatTime } from "@/lib/api";
import type { AuditRow, Detail, Entry, ExtractedItem, Finding, Item, Patient } from "@/lib/types";

const BUSY = new Set(["processing", "screening"]);
const DONE = new Set(["approved", "approved_with_override", "escalated"]);

const SCOPE_LABEL: Record<string, string> = {
  allergies: "allergies", active_medications: "current medicines", vitals: "weight, height and blood type",
  history: "medical history", past_prescriptions: "past prescriptions",
};

const AUDIT_LABEL: Record<string, string> = {
  "prescription.created": "Prescription created",
  "extraction.completed": "Prescription read",
  "confirmation.requested": "Staff confirmation requested",
  "extraction.corrected": "Value corrected",
  "extraction.line_added": "Value added",
  "extraction.line_removed": "Line removed",
  "extraction.confirmed": "Reading confirmed",
  "patient.allergies_recorded": "Allergies recorded",
  "patient.medications_recorded": "Current medicines recorded",
  "record.entry_added": "Added to the patient's record",
  "dispense.recorded": "Recorded as dispensed",
  "patient.allergies_reported": "Allergies reported at the counter",
  "patient.active_medications_reported": "Current medicines reported at the counter",
  "patient.read": "Patient record read (with consent)",
  "patient.read_refused": "Patient record not read (no consent)",
  "review.requested": "Sent to pharmacist",
  "finding.overridden": "Alert overridden",
  "decision.approve": "Approved",
  "decision.override": "Approved with override",
  "decision.escalate": "Escalated to prescriber",
  "run.failed": "Processing failed",
};

function describeAudit(row: AuditRow): string {
  const parts: string[] = [];
  if (row.entity) parts.push(row.entity);
  if (row.before && "value" in row.before) parts.push(`“${row.before.value ?? "empty"}” → “${row.after?.value ?? "empty"}”`);
  else if (row.after) parts.push(Object.entries(row.after).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") || "none" : v}`).join(", "));
  if (row.reason_code) parts.push(`reason: ${row.reason_code}`);
  if (row.note) parts.push(`note: ${row.note}`);
  return parts.join(" · ");
}

const norm = (v: unknown) => String(v ?? "").toLowerCase().split(/\s+/).filter(Boolean).join(" ");

/** Where an allergy or medicine in this review came from: the record entry behind it, or the counter. */
function sourceOf(patient: Patient, kind: "allergy" | "medication", item: Record<string, unknown>): string | null {
  if (!patient.entries) return null;  // a review from before record entries existed
  const key = kind === "allergy" ? [norm(item.substance)] : [norm(item.name), norm(item.strength)];
  const entry = (patient.entries ?? []).find((e: Entry) => e.kind === kind
    && (kind === "allergy" ? [norm(e.body.substance)] : [norm(e.body.name), norm(e.body.strength)]).join("|") === key.join("|"));
  if (entry) return provenance(entry, "professional");
  return patient.access === "granted" ? "Reported at the counter for this review" : "Reported at the counter (this review only)";
}

function NoneSource({ patient, kind }: { patient: Patient; kind: "no_known_allergies" | "no_current_medications" }) {
  if (!patient.entries) return null;
  const entry = patient.entries.find((e) => e.kind === kind);
  return <div className="fact-source">{entry ? provenance(entry, "professional") : "Reported at the counter"}</div>;
}

function lineSummary(item: Item): { title: string; sub: string } {
  const source: ExtractedItem = item.confirmed ?? item.extracted;
  const text = (name: keyof ExtractedItem) => {
    const value = (source[name] as { value: unknown } | undefined)?.value;
    return typeof value === "string" ? value : "";
  };
  const directions = [text("dose"), text("frequency"), text("duration") && `for ${text("duration")}`].filter(Boolean).join(" · ");
  const identity = item.reconciled?.subject
    ? `${item.reconciled.subject}${item.reconciled.drug_class ? ` · ${item.reconciled.drug_class}` : ""}`
    : "Not identified in the catalogue";
  return { title: [text("drug_name"), text("strength"), text("form")].filter(Boolean).join(" "), sub: [directions, identity].filter(Boolean).join(" — ") };
}

function PrescriptionView({ id }: { id: string }) {
  const { user, meta } = useSession();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const statusRef = useRef<string>("");

  const load = useCallback(async () => {
    try {
      const data = await api<Detail>(`/prescriptions/${id}`);
      setDetail(data);
      statusRef.current = data.prescription.status;
      setAudit(await api<AuditRow[]>(`/prescriptions/${id}/audit`));
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }, [id]);

  useEffect(() => {
    load();
    // Live progress when the stream is available; polling covers the rest.
    let source: EventSource | null = null;
    try {
      source = new EventSource(`/api/prescriptions/${id}/events`);
      source.onmessage = () => load();
      source.onerror = () => { source?.close(); source = null; };
    } catch { /* polling only */ }
    const timer = setInterval(() => {
      if (!DONE.has(statusRef.current)) load();
    }, 2000);
    return () => { clearInterval(timer); source?.close(); };
  }, [id, load]);

  if (error && !detail) return <div className="notice error" role="alert">{error}</div>;
  if (!detail) return <PageSkeleton detail />;

  const { prescription, patient, items, findings } = detail;
  const status = prescription.status;
  const image = prescription.has_image && prescription.image_width && prescription.image_height
    ? { src: `/api/prescriptions/${id}/image`, width: prescription.image_width, height: prescription.image_height }
    : null;
  const showFindings = status === "awaiting_decision" || DONE.has(status);
  const findingsFor = (lineNo: number): Finding[] => findings.filter((f) => f.item_ids.includes(`rx:${lineNo}`));
  const shown = new Set<string>();
  const alertedLines = new Set(findings.filter((f) => f.disposition === "alert").flatMap((f) => f.item_ids));

  return (
    <div className="stack">
      <div>
        <p className="small" style={{ margin: 0 }}><Link href="/queue">← Queue</Link></p>
        <PageHead icon={<IconRx size={26} />} title={<>Prescription <span className="mono">{id}</span></>} subtitle={
          <div className="row">
            <StatusPill status={status} />
            {showFindings && <OutcomeBadge outcome={prescription.outcome} rank={Math.max(0, ...findings.filter((f) => f.disposition === "alert").map((f) => (f.severity === "contraindicated" ? 3 : f.severity === "major" ? 2 : 1)))} />}
            <span className="muted small">
              {prescription.entry_mode === "image" ? `Read from image (${prescription.extractor})` : detail.e_prescription ? "From an e-prescription" : "Typed entry"} by {prescription.created_by}, {formatTime(prescription.created_at)}
            </span>
          </div>
        } />
      </div>

      {detail.e_prescription && (
        <div className="notice info">
          <strong>E-prescription</strong> written by {detail.e_prescription.doctor_name} (registration {detail.e_prescription.licence_number}) at {detail.e_prescription.clinic_name}, {formatTime(detail.e_prescription.issued_at)}.
          {detail.e_prescription.note && <> Doctor&apos;s note: “{detail.e_prescription.note}”</>}
          <div className="small" style={{ marginTop: "0.3rem" }}>
            {detail.e_prescription.state === "issued" && "Approving it fills it; it can be filled only once. Escalating leaves it open, and the doctor sees your note."}
            {detail.e_prescription.state === "filled" && "This e-prescription has been filled."}
            {detail.e_prescription.state === "cancelled" && "The doctor cancelled this e-prescription: do not dispense from it."}
            {detail.e_prescription.state === "expired" && "This e-prescription has expired: do not dispense from it."}
          </div>
        </div>
      )}
      {status === "failed" && <div className="notice error" role="alert">Processing failed: {prescription.error}. Create the prescription again; nothing was approved.</div>}
      {BUSY.has(status) && (
        <div className="notice info row" role="status">
          <span className="spinner" aria-hidden />
          {status === "processing" ? "Reading the prescription and checking the catalogue…" : "Applying the safety rules…"}
        </div>
      )}
      {prescription.decision && (
        <div className={`notice ${status === "escalated" ? "warn" : "info"}`}>
          <strong>{AUDIT_LABEL[`decision.${prescription.decision.action}`]}</strong> by {prescription.decision.by}, {formatTime(prescription.decision.at)}
          {prescription.decision.note && <> — “{prescription.decision.note}”</>}
          {detail.dispense && (
            <div className="small" style={{ marginTop: "0.3rem" }}>
              Recorded as dispensed ({detail.dispense.items.length} line{detail.dispense.items.length === 1 ? "" : "s"}).{" "}
              {detail.dispense.added_to_record
                ? "Added to the patient's current medicines until each course ends; the patient has been told."
                : prescription.patient_id
                  ? "Not added to the patient's record: no consent covering current medicines was in force."
                  : "Kept in your pharmacy's records only, as the patient was not identified."}
            </div>
          )}
        </div>
      )}

      <div className="split">
        <div className="stack">
          {patient && (
            <section className="card" aria-labelledby="patient-title">
              <h2 id="patient-title">
                {patient.name ?? prescription.patient_name ?? "Patient not identified"}{" "}
                <span className="muted small">{[patient.age && `${patient.age} y`, patient.sex].filter(Boolean).join(" · ")}</span>
              </h2>
              {patient.access === "granted" && (
                <p className="muted small">Record shared by the patient&apos;s consent{patient.scope?.length ? `: ${patient.scope.map((s) => SCOPE_LABEL[s] ?? s).join(", ")}` : ""}.</p>
              )}
              {patient.access === "no_consent" && (
                <div className="notice warn small" style={{ marginBottom: "0.7rem" }}>No consent was in force when this review ran, so the patient&apos;s record was not read. Only what the patient reported is used.</div>
              )}
              {patient.access === "paused" && (
                <div className="notice warn small" style={{ marginBottom: "0.7rem" }}>Your access to patient records is paused while a PharmaLens administrator reviews recent activity, so the record was not read. Only what the patient reported is used.</div>
              )}
              {patient.access === "unidentified" && (
                <div className="notice small" style={{ marginBottom: "0.7rem" }}>Patient not identified: no record was read. Only what the patient reported at the counter is used.</div>
              )}
              <div className="patient-facts">
                <div>
                  <strong>Allergies</strong>
                  {patient.allergies === null ? <div className="unknown">Not recorded</div>
                    : patient.allergies.length === 0 ? <div className="muted">None recorded<NoneSource patient={patient} kind="no_known_allergies" /></div>
                    : <ul>{patient.allergies.map((a) => <li key={a.substance}>{a.substance}{a.reaction ? ` (${a.reaction})` : ""}<div className="fact-source">{sourceOf(patient, "allergy", a as unknown as Record<string, unknown>)}{patient.entries?.some((e) => e.kind === "allergy" && e.disputed && norm(e.body.substance) === norm(a.substance)) && " · disputed by the patient"}</div></li>)}</ul>}
                </div>
                <div>
                  <strong>Current medicines</strong>
                  {patient.active_medications === null ? <div className="unknown">Not recorded</div>
                    : patient.active_medications.length === 0 ? <div className="muted">None recorded<NoneSource patient={patient} kind="no_current_medications" /></div>
                    : <ul>{patient.active_medications.map((m, i) => <li key={i}>{[m.name, m.strength, m.dose, m.frequency].filter(Boolean).join(" ")}<div className="fact-source">{sourceOf(patient, "medication", m as unknown as Record<string, unknown>)}</div></li>)}</ul>}
                </div>
              </div>
            </section>
          )}
          {image ? (
            <section className="card" aria-labelledby="image-title">
              <h2 id="image-title">Original prescription</h2>
              <div className="rx-image">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={image.src} alt="Uploaded prescription" />
                {items.filter((item) => item.bbox).map((item) => {
                  const [x1, y1, x2, y2] = item.bbox as number[];
                  return (
                    <div key={item.line_no} className={`rx-box ${showFindings && alertedLines.has(`rx:${item.line_no}`) ? "alerted" : ""}`}
                      style={{ left: `${(x1 / image.width) * 100}%`, top: `${(y1 / image.height) * 100}%`, width: `${((x2 - x1) / image.width) * 100}%`, height: `${((y2 - y1) / image.height) * 100}%` }}>
                      <span>{item.line_no}</span>
                    </div>
                  );
                })}
              </div>
            </section>
          ) : (
            <section className="card"><h2>Original prescription</h2><p className="muted">{detail.e_prescription ? "Written and signed by the doctor as an e-prescription; there is no paper copy." : "Typed in by staff; no image was uploaded."}</p></section>
          )}
        </div>

        <div className="stack">
          {status === "awaiting_confirmation" && <ConfirmationForm key={`${prescription.updated_at}`} detail={detail} onDone={load} />}

          {showFindings && (
            <section aria-labelledby="review-title">
              <h2 id="review-title">Medication lines and alerts</h2>
              {findings.length === 0 && (
                <div className="notice info">No rule fired for this prescription against the patient&apos;s recorded allergies, conditions and current medicines, or against the dose limits. The pharmacist still makes the decision.</div>
              )}
              {items.map((item) => {
                const summary = lineSummary(item);
                const own = findingsFor(item.line_no).filter((f) => !shown.has(f.finding_id));
                own.forEach((f) => shown.add(f.finding_id));
                return (
                  <div className="line-block" key={item.line_no}>
                    <div className="line-title">{item.line_no}. {summary.title}</div>
                    <div className="line-sub">{summary.sub}</div>
                    {/* Alerts sit beside the line they concern. */}
                    {own.length > 0 && <div style={{ marginTop: "0.7rem" }}>{own.map((f) => <FindingCard key={f.finding_id} finding={f} image={image} overrideReasons={meta?.override_reasons} />)}</div>}
                    {findingsFor(item.line_no).some((f) => !own.includes(f)) && <div className="muted small" style={{ marginTop: "0.5rem" }}>Also involved in an alert shown above.</div>}
                  </div>
                );
              })}
              {findings.some((f) => !shown.has(f.finding_id)) && (
                <div className="line-block">
                  <div className="line-title">Patient record</div>
                  <div style={{ marginTop: "0.7rem" }}>
                    {findings.filter((f) => !shown.has(f.finding_id)).map((f) => <FindingCard key={f.finding_id} finding={f} image={image} overrideReasons={meta?.override_reasons} />)}
                  </div>
                </div>
              )}
            </section>
          )}

          {status === "awaiting_decision" && (detail.can.decide
            ? <DecisionPanel detail={detail} overrideReasons={meta?.override_reasons ?? {}} onDone={load} />
            : <div className="notice">Waiting for a pharmacist to review and decide. {user.role === "staff" && "Staff cannot approve prescriptions."}</div>)}

          {!showFindings && status !== "awaiting_confirmation" && items.length > 0 && (
            <section className="card"><h2>Medication lines</h2>
              {items.map((item) => { const s = lineSummary(item); return <p key={item.line_no}><strong>{item.line_no}. {s.title}</strong><br /><span className="muted small">{s.sub}</span></p>; })}
            </section>
          )}
        </div>
      </div>

      <section className="card">
        <details>
          <summary>How this review was produced ({prescription.trace.length} agent steps)</summary>
          <ul className="timeline" style={{ marginTop: "0.6rem" }}>
            {prescription.trace.map((step, i) => (
              <li key={i}><span className="muted">{formatClock(step.at)}</span><strong>{step.agent}</strong><span>{step.summary} <span className="muted mono">[{step.tool}]</span></span></li>
            ))}
          </ul>
          <p className="muted small" style={{ marginTop: "0.6rem" }}>
            Only the first step can use an AI model, to read an image. Which alerts appear is decided by curated rules{prescription.kb_version ? <> (version <span className="mono">{prescription.kb_version}</span>)</> : null}, not by a model.
          </p>
        </details>
      </section>

      <section className="card">
        <details open={DONE.has(status)}>
          <summary>Audit trail ({audit.length} entries)</summary>
          <ul className="timeline" style={{ marginTop: "0.6rem" }}>
            {audit.map((row) => (
              <li key={row.id}>
                <span className="muted">{formatClock(row.at)}</span>
                <span><strong>{AUDIT_LABEL[row.action] ?? row.action}</strong><br /><span className="muted small">{row.actor_id} ({row.actor_role})</span></span>
                <span className="small">{describeAudit(row)}</span>
              </li>
            ))}
          </ul>
        </details>
      </section>
    </div>
  );
}

export default function Page() {
  const params = useParams<{ id: string }>();
  return <Shell><PrescriptionView id={params.id} /></Shell>;
}
