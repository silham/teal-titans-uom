"use client";

import { useState } from "react";
import { ApiError, postJson } from "@/lib/api";
import type { Detail } from "@/lib/types";
import { SeverityBadge } from "./Badges";

export default function DecisionPanel({ detail, overrideReasons, onDone }: {
  detail: Detail; overrideReasons: Record<string, string>; onDone: () => void;
}) {
  const { prescription, findings } = detail;
  const highRisk = findings.filter((f) => f.disposition === "alert" && (f.severity === "major" || f.severity === "contraindicated"));
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [error, setError] = useState<ApiError | Error | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const overrideReady = highRisk.every((f) => reasons[f.finding_id] && (reasons[f.finding_id] !== "other" || (notes[f.finding_id] ?? "").trim()));

  async function send(action: "approve" | "override" | "escalate") {
    setBusy(action);
    setError(null);
    const body = {
      action,
      note: note.trim() || null,
      overrides: action === "override"
        ? highRisk.map((f) => ({ finding_id: f.finding_id, reason_code: reasons[f.finding_id], note: (notes[f.finding_id] ?? "").trim() || null }))
        : [],
    };
    try {
      await postJson(`/prescriptions/${prescription.prescription_id}/decision`, body);
      onDone();
    } catch (err) {
      setError(err as Error);
      setBusy(null);
    }
  }

  return (
    <section className="card stack" aria-labelledby="decision-title">
      <div>
        <h2 id="decision-title">Pharmacist decision</h2>
        <p className="muted small">
          Your decision is recorded in the audit trail under your name. PharmaLens does not dispense, substitute or change any medicine.
        </p>
      </div>
      {error && (
        <div className="notice error" role="alert">
          {error.message}
          {error instanceof ApiError && error.problems.length > 0 && <ul>{error.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        </div>
      )}

      {highRisk.length > 0 && (
        <div>
          <h3>To proceed despite these alerts, give a reason for each</h3>
          {highRisk.map((finding) => (
            <div className="decision-row" key={finding.finding_id}>
              <div className="row" style={{ marginBottom: "0.4rem" }}>
                <SeverityBadge finding={finding} />
                <strong>{finding.what}</strong>
              </div>
              <div className="row" style={{ alignItems: "flex-start" }}>
                <div style={{ flex: "1 1 220px" }}>
                  <label htmlFor={`reason-${finding.finding_id}`}>Reason</label>
                  <select id={`reason-${finding.finding_id}`} value={reasons[finding.finding_id] ?? ""}
                    onChange={(e) => setReasons((current) => ({ ...current, [finding.finding_id]: e.target.value }))}>
                    <option value="">Choose a reason…</option>
                    {Object.entries(overrideReasons).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
                  </select>
                </div>
                <div style={{ flex: "2 1 280px" }}>
                  <label htmlFor={`note-${finding.finding_id}`}>Note {reasons[finding.finding_id] === "other" ? "(required)" : "(optional)"}</label>
                  <input id={`note-${finding.finding_id}`} type="text" maxLength={300} value={notes[finding.finding_id] ?? ""}
                    onChange={(e) => setNotes((current) => ({ ...current, [finding.finding_id]: e.target.value }))} />
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      <div>
        <label htmlFor="decision-note">Decision note (optional)</label>
        <input id="decision-note" type="text" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
      </div>

      <div className="row">
        {highRisk.length === 0 ? (
          <button className="primary" disabled={busy !== null} onClick={() => send("approve")}>
            {busy === "approve" ? "Recording…" : findings.length ? "Reviewed: approve" : "Approve"}
          </button>
        ) : (
          <button className="danger" disabled={busy !== null || !overrideReady} onClick={() => send("override")}>
            {busy === "override" ? "Recording…" : "Override and approve"}
          </button>
        )}
        <button disabled={busy !== null} onClick={() => send("escalate")}>
          {busy === "escalate" ? "Recording…" : "Escalate to prescriber"}
        </button>
        {highRisk.length > 0 && !overrideReady && <span className="muted small">Approval is blocked until each major or contraindicated alert has a reason.</span>}
      </div>
    </section>
  );
}
