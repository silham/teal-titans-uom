"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ApiError, api, formatClock, postJson } from "@/lib/api";
import type { CaptureSession, Scan } from "@/lib/types";

const WAITING: Record<CaptureSession["purpose"], string> = {
  prescription_image: "Take the photo with your paired phone. It appears here as soon as you send it.",
  patient_code: "Scan the code in the patient's PharmaLens app with your paired phone. The patient then allows access in their app.",
  e_prescription: "Scan the e-prescription's code in the patient's PharmaLens app with your paired phone. It appears here as soon as you send it.",
};

/** Open a capture session and wait for this member's paired phone to fill it. A session still open
 *  when this unmounts is cancelled. */
export default function PhoneCapture({ purpose, onScan, onCancel }: {
  purpose: CaptureSession["purpose"]; onScan: (scan: Scan) => void; onCancel: () => void;
}) {
  const [session, setSession] = useState<CaptureSession | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [noPhone, setNoPhone] = useState(false);
  const open = useRef<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    postJson<CaptureSession>("/scanning/sessions", { purpose })
      .then((created) => { if (!cancelled) { setSession({ ...created, status: "open" }); open.current = created.session_id; } })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 409) setNoPhone(true);
        else setError(err instanceof ApiError ? err.message : "Could not reach the server.");
      });
    return () => {
      cancelled = true;
      if (open.current) postJson(`/scanning/sessions/${open.current}/cancel`, {}).catch(() => undefined);
    };
  }, [purpose]);

  useEffect(() => {
    if (!session || session.status !== "open") return;
    const timer = setInterval(() => {
      api<CaptureSession>(`/scanning/sessions/${session.session_id}`).then((latest) => {
        setSession(latest);
        if (latest.status === "filled" && latest.scan) {
          open.current = null;
          onScan(latest.scan);
        }
      }).catch(() => undefined);
    }, 1500);
    return () => clearInterval(timer);
  }, [session, onScan]);

  if (noPhone) {
    return (
      <div className="notice warn" role="status">
        You have no paired phone yet. <Link href="/phones">Pair one</Link>, then try again.{" "}
        <button type="button" className="ghost" onClick={onCancel}>Back</button>
      </div>
    );
  }
  if (error) return <div className="notice error" role="alert">{error} <button type="button" className="ghost" onClick={onCancel}>Back</button></div>;
  return (
    <div className="consent-steps">
      <div className="notice info row" role="status">
        <span className="spinner" aria-hidden style={{ flex: "none" }} />
        <span style={{ flex: "1 1 0", minWidth: 0 }}>
          {session?.status === "expired" ? "This request to your phone has expired." : WAITING[purpose]}
          {session?.status === "open" && <> Waiting until {formatClock(session.expires_at)}.</>}
        </span>
      </div>
      <div><button type="button" className="ghost" onClick={onCancel}>Cancel</button></div>
    </div>
  );
}

/** What the phone's own checks said about a photo. */
export function QualityNote({ scan }: { scan: Scan }) {
  const warnings = scan.quality?.warnings ?? [];
  if (!warnings.length) return null;
  return <div className="notice warn small">The phone flagged this photo: {warnings.join("; ")}. Check it is readable before you start.</div>;
}
