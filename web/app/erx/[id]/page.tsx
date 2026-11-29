"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import FindingCard from "@/components/FindingCard";
import Shell, { useSession } from "@/components/Shell";
import { PageSkeleton } from "@/components/Skeleton";
import { ApiError, api, formatTime, postJson } from "@/lib/api";
import { ERX_ACTION, ERX_STATE, FINDING_TYPE, erxLineText } from "@/lib/labels";
import type { ClinicErx } from "@/lib/types";
import PageHead from "@/components/PageHead";
import { IconRx } from "@/components/icons";

const RESOLUTION: Record<string, string> = { acknowledged: "acknowledged", overridden: "overridden", escalated: "escalated" };

function EPrescription({ id }: { id: string }) {
  const { meta } = useSession();
  const [erx, setErx] = useState<ClinicErx | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState("");

  const load = useCallback(() => {
    api<ClinicErx>(`/erx/${id}`).then((row) => { setErx(row); setError(null); }).catch((err) => setError(err.message));
  }, [id]);
  useEffect(load, [load]);

  async function cancel() {
    setError(null);
    try {
      await postJson(`/erx/${id}/cancel`, { reason: reason.trim() });
      setCancelling(false);
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  if (!erx) {
    return error ? (
      <div className="stack">
        <p className="small" style={{ margin: 0 }}><Link href="/erx">← Prescriptions</Link></p>
        <div className="notice error" role="alert">{error}</div>
      </div>
    ) : <PageSkeleton />;
  }

  const state = ERX_STATE[erx.state];
  const acknowledged = Object.fromEntries(erx.acknowledgements.map((a) => [a.finding_id, a.reason]));
  return (
    <div className="stack">
      <div>
        <p className="small" style={{ margin: 0 }}><Link href="/erx">← Prescriptions</Link></p>
        <PageHead icon={<IconRx size={26} />}
          title={<>{erx.patient_name} <span className={`pill ${state.pill}`} style={{ verticalAlign: "middle" }}>{state.label}</span></>}
          actions={erx.can?.cancel && !cancelling ? <button type="button" onClick={() => setCancelling(true)}>Cancel prescription</button> : undefined}
          subtitle={<>
            Written by {erx.doctor_name} (registration {erx.licence_number}) at {erx.clinic_name}, {formatTime(erx.issued_at)}.
            {erx.state === "issued" && <> Can be filled once until {formatTime(erx.expires_at)}.</>}
            {erx.state === "filled" && erx.filled_by_name && <> Filled at {erx.filled_by_name}{erx.filled_at && `, ${formatTime(erx.filled_at)}`}.</>}
            {erx.state === "cancelled" && <> Cancelled{erx.cancelled_at && ` ${formatTime(erx.cancelled_at)}`}: {erx.cancel_reason}</>}
          </>} />
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      {erx.intact === false && (
        <div className="notice error" role="alert">This e-prescription no longer matches what was signed. Pharmacies will refuse it; write a new one.</div>
      )}

      {cancelling && (
        <section className="card stack" aria-labelledby="cancel-title">
          <h2 id="cancel-title" style={{ margin: 0 }}>Cancel this prescription</h2>
          <p className="muted small" style={{ margin: 0 }}>No pharmacy can fill it afterwards. The patient is told, and sees your reason.</p>
          <div>
            <label htmlFor="reason">Reason</label>
            <textarea id="reason" rows={2} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
          </div>
          <div className="row">
            <button type="button" className="primary" disabled={reason.trim().length < 10} onClick={cancel}>Cancel prescription</button>
            <button type="button" className="ghost" onClick={() => setCancelling(false)}>Keep it</button>
          </div>
        </section>
      )}

      <section className="card stack" aria-labelledby="lines-title">
        <h2 id="lines-title" style={{ margin: 0 }}>Medicines</h2>
        <ul className="erx-lines">
          {erx.items.map((line) => (
            <li key={line.line_no}>
              {erxLineText(line)}
              {line.ingredients && <div className="muted small">{line.ingredients}</div>}
            </li>
          ))}
        </ul>
        {erx.note && <p style={{ margin: 0 }}><strong>Note to the pharmacist:</strong> {erx.note}</p>}
      </section>

      <section className="card flush" aria-labelledby="outcomes-title">
        <div className="card-head"><h2 id="outcomes-title" style={{ margin: 0 }}>Pharmacists&apos; decisions</h2></div>
        <div className="stack" style={{ padding: "0.9rem 1.2rem" }}>
          {(erx.outcomes ?? []).length === 0 && <p className="muted" style={{ margin: 0 }}>No pharmacy has reviewed it yet.</p>}
          {(erx.outcomes ?? []).map((o) => (
            <div key={o.prescription_id} className={`outcome ${o.action}`}>
              <strong>{ERX_ACTION[o.action]}</strong> <span className="muted small">· {o.pharmacy_name}, {o.pharmacist_name}, {formatTime(o.created_at)}</span>
              {o.note && <p style={{ margin: "0.25rem 0 0" }}>“{o.note}”</p>}
              {o.findings.length > 0 && (
                <ul className="small" style={{ margin: "0.3rem 0 0", paddingLeft: "1.1rem" }}>
                  {o.findings.map((f, i) => (
                    <li key={i}>
                      {FINDING_TYPE[f.type] ?? f.type}{f.severity ? ` (${f.severity})` : f.disposition === "requires_review" ? " (needed review)" : ""}: {RESOLUTION[f.resolution] ?? f.resolution}
                      {f.reason_code && <> — {meta?.override_reasons?.[f.reason_code] ?? f.reason_code}</>}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
          <p className="muted small" style={{ margin: 0 }}>
            Pharmacies screen it again against what the patient lets them see, so their findings can differ from yours.
          </p>
        </div>
      </section>

      <section className="card stack" aria-labelledby="screening-title">
        <div>
          <h2 id="screening-title" style={{ margin: 0 }}>When you wrote it</h2>
          <p className="muted small" style={{ margin: 0 }}>
            Screened against the record your clinic could see (knowledge base {erx.kb_version}). Only your clinic sees this and your reasons.
          </p>
        </div>
        {erx.screening.findings.length === 0 && <p className="muted" style={{ margin: 0 }}>No findings.</p>}
        {erx.screening.findings.map((finding) => (
          <div key={finding.finding_id} className="stack">
            <FindingCard finding={finding} image={null} />
            {acknowledged[finding.finding_id] && (
              <p className="small" style={{ margin: 0 }}><strong>Your reason:</strong> {acknowledged[finding.finding_id]}</p>
            )}
          </div>
        ))}
      </section>
    </div>
  );
}

export default function Page() {
  const params = useParams<{ id: string }>();
  return <Shell><EPrescription id={params.id} /></Shell>;
}
