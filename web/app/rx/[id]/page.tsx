"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import Shell, { useSession } from "@/components/Shell";
import { OutcomeBadge, StatusPill } from "@/components/Badges";
import ConfirmationForm from "@/components/ConfirmationForm";
import DecisionPanel from "@/components/DecisionPanel";
import FindingCard from "@/components/FindingCard";
import { api, formatClock, formatTime } from "@/lib/api";
import type { AuditRow, Detail, ExtractedItem, Finding, Item } from "@/lib/types";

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
  if (!detail) return <p className="muted row"><span className="spinner" aria-hidden /> Loading…</p>;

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
      <div className="spread">
        <div>
          <p className="small" style={{ margin: 0 }}><Link href="/">← Queue</Link></p>
          <h1>Prescription <span className="mono">{id}</span></h1>
          <div className="row">
            <StatusPill status={status} />
            {showFindings && <OutcomeBadge outcome={prescription.outcome} rank={Math.max(0, ...findings.filter((f) => f.disposition === "alert").map((f) => (f.severity === "contraindicated" ? 3 : f.severity === "major" ? 2 : 1)))} />}
            <span className="muted small">
              {prescription.entry_mode === "image" ? `Read from image (${prescription.extractor})` : "Typed entry"} by {prescription.created_by}, {formatTime(prescription.created_at)}
            </span>
          </div>
        </div>
      </div>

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
              {patient.access === "unidentified" && (
                <div className="notice small" style={{ marginBottom: "0.7rem" }}>Patient not identified: no record was read. Only what the patient reported at the counter is used.</div>
              )}
              <div className="patient-facts">
                <div>
                  <strong>Allergies</strong>
                  {patient.allergies === null ? <div className="unknown">Not recorded</div>
                    : patient.allergies.length === 0 ? <div className="muted">None recorded</div>
                    : <ul>{patient.allergies.map((a) => <li key={a.substance}>{a.substance}{a.reaction ? ` (${a.reaction})` : ""}</li>)}</ul>}
                </div>
                <div>
                  <strong>Current medicines</strong>
                  {patient.active_medications === null ? <div className="unknown">Not recorded</div>
                    : patient.active_medications.length === 0 ? <div className="muted">None recorded</div>
                    : <ul>{patient.active_medications.map((m, i) => <li key={i}>{[m.name, m.strength, m.dose, m.frequency].filter(Boolean).join(" ")}</li>)}</ul>}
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
            <section className="card"><h2>Original prescription</h2><p className="muted">Typed in by staff; no image was uploaded.</p></section>
          )}
        </div>

        <div className="stack">
          {status === "awaiting_confirmation" && <ConfirmationForm key={`${prescription.updated_at}`} detail={detail} onDone={load} />}

          {showFindings && (
            <section aria-labelledby="review-title">
              <h2 id="review-title">Medication lines and alerts</h2>
              {findings.length === 0 && (
                <div className="notice info">No rule fired for this prescription against the patient&apos;s recorded allergies and current medicines. The pharmacist still makes the decision.</div>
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
