"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { QualityNote } from "@/components/PhoneCapture";
import { ApiError, api, formatTime, postJson } from "@/lib/api";
import type { Scan } from "@/lib/types";

/** Scans sent from the pharmacy's phones with no page waiting for them. */
export default function IncomingScans() {
  const [scans, setScans] = useState<Scan[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Scan[]>("/scanning/scans").then(setScans).catch(() => undefined);
  }, []);
  useEffect(() => {
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [load]);

  async function discard(scan: Scan) {
    if (!window.confirm("Discard this scan? Its photo is deleted.")) return;
    try {
      await postJson(`/scanning/scans/${scan.scan_id}/discard`, {});
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  if (scans.length === 0) return null;
  return (
    <section className="card stack" aria-labelledby="incoming-title">
      <div>
        <h2 id="incoming-title" style={{ marginBottom: "0.2rem" }}>Incoming scans ({scans.length})</h2>
        <p className="muted small" style={{ margin: 0 }}>Sent from your pharmacy&apos;s phones with no page waiting. Unused scans are deleted after a day.</p>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="scan-grid">
        {scans.map((scan) => (
          <div key={scan.scan_id} className="scan-tile">
            {scan.kind === "prescription_image" ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={`/api/scanning/scans/${scan.scan_id}/image`} alt="Scanned prescription" />
            ) : (
              <div className="scan-code">{scan.kind === "e_prescription" ? "E-prescription" : "Patient code"}</div>
            )}
            <div className="small">
              <strong>{scan.kind === "prescription_image" ? "Prescription photo" : scan.kind === "e_prescription" ? "E-prescription to fill" : "Patient asked for consent"}</strong>
              <div className="muted">{scan.member_name} · {formatTime(scan.created_at)}</div>
              {scan.returned && <div className="muted">Sent to a page that was closed before it was used.</div>}
            </div>
            <QualityNote scan={scan} />
            <div className="row">
              <Link className="button primary" href={
                scan.kind === "prescription_image" ? `/new?scan=${scan.scan_id}`
                  : scan.kind === "e_prescription" ? `/new?erx=${scan.e_prescription_id}${scan.consent_request_id ? `&consent_request=${scan.consent_request_id}` : ""}&scan=${scan.scan_id}`
                    : `/new?consent_request=${scan.consent_request_id}&scan=${scan.scan_id}`}>
                {scan.kind === "patient_code" ? "Continue" : "Start review"}
              </Link>
              <button type="button" className="ghost" onClick={() => discard(scan)}>Discard</button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
