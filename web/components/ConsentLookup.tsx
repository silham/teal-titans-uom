"use client";

import { useEffect, useRef, useState } from "react";
import { useSession } from "@/components/Shell";
import { ApiError, api, formatClock, postJson } from "@/lib/api";
import type { ConsentRequest } from "@/lib/types";

const ENDED: Record<string, string> = {
  denied: "The patient declined.",
  expired: "The request expired before it was approved.",
  locked: "Too many wrong codes were entered.",
  cancelled: "The request was cancelled.",
};

/** Ask a patient for consent by NIC: they approve in the app, or read back the code from their email.
 *  A request still pending when this unmounts is cancelled. */
export default function ConsentLookup({ purpose, scope, durationHours, onApproved, initial }: {
  purpose: "dispense" | "consult"; scope?: string[]; durationHours?: number;
  onApproved: (request: ConsentRequest) => void;
  /** A request already made (for example by scanning the patient's code with a phone). */
  initial?: ConsentRequest | null;
}) {
  const { meta } = useSession();
  const [nic, setNic] = useState("");
  const [request, setRequest] = useState<ConsentRequest | null>(initial ?? null);

  useEffect(() => {
    if (initial?.status === "approved") onApproved(initial);
  }, [initial, onApproved]);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState<{ patient_id: string; name: string; nic: string }[]>([]);
  const latest = useRef<ConsentRequest | null>(null);
  latest.current = request;

  useEffect(() => {
    if (meta?.demo_organisation) api<typeof demo>("/consent/demo/patients").then(setDemo).catch(() => undefined);
  }, [meta?.demo_organisation]);

  useEffect(() => () => {
    const pending = latest.current;
    if (pending?.status === "pending") postJson(`/consent/${pending.request_id}/cancel`, {}).catch(() => undefined);
  }, []);

  // While a request is pending, watch for the patient approving it in the app.
  useEffect(() => {
    if (!request || request.status !== "pending") return;
    const timer = setInterval(() => {
      api<ConsentRequest>(`/consent/${request.request_id}`).then((next) => {
        setRequest(next);
        if (next.status === "approved") onApproved(next);
      }).catch(() => undefined);
    }, 2500);
    return () => clearInterval(timer);
  }, [request, onApproved]);

  async function ask(event?: React.FormEvent, value?: string) {
    event?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await postJson<ConsentRequest>("/consent", {
        nic: value ?? nic, purpose, ...(scope ? { scope } : {}), ...(durationHours ? { duration_hours: durationHours } : {}),
      });
      setRequest(created);
      setCode("");
      if (created.status === "approved") onApproved(created);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
    setBusy(false);
  }

  async function submitCode(event: React.FormEvent) {
    event.preventDefault();
    if (!request) return;
    setBusy(true);
    setError(null);
    try {
      const approved = await postJson<ConsentRequest>(`/consent/${request.request_id}/otp`, { code });
      setRequest(approved);
      onApproved(approved);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
      api<ConsentRequest>(`/consent/${request.request_id}`).then(setRequest).catch(() => undefined);
    }
    setBusy(false);
  }

  function reset() {
    if (request?.status === "pending") postJson(`/consent/${request.request_id}/cancel`, {}).catch(() => undefined);
    setRequest(null);
    setNic("");
    setCode("");
    setError(null);
  }

  return (
    <div className="stack">
      {error && <div className="notice error" role="alert">{error}</div>}

      {!request && (
        <form className="row" onSubmit={ask}>
          <div className="grow" style={{ maxWidth: 320 }}>
            <label htmlFor="nic">NIC number</label>
            <input id="nic" type="text" autoComplete="off" placeholder="200012345678 or 001234567V" value={nic}
              onChange={(e) => setNic(e.target.value.toUpperCase())} required />
          </div>
          <button type="submit" className="primary" disabled={busy || nic.trim().length < 10} style={{ alignSelf: "flex-end" }}>
            {busy ? "Asking…" : "Ask for access"}
          </button>
        </form>
      )}

      {request && request.status === "pending" && (
        <div className="consent-steps">
          <div className="notice info row" role="status">
            <span className="spinner" aria-hidden style={{ flex: "none" }} />
            <span style={{ flex: "1 1 0", minWidth: 0 }}>Waiting for the patient. {request.message ?? "If this person is registered with PharmaLens, they have been asked to approve."}</span>
          </div>
          <form className="row" onSubmit={submitCode}>
            <div>
              <label htmlFor="consent-code">Code the patient reads to you</label>
              <input id="consent-code" className="code-input" type="text" inputMode="numeric" maxLength={6} autoComplete="off"
                value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
            </div>
            <button type="submit" className="primary" disabled={busy || code.length !== 6} style={{ alignSelf: "flex-end" }}>Check code</button>
            <span className="muted small" style={{ alignSelf: "flex-end" }}>
              {request.code_attempts_left ?? 5} attempt{request.code_attempts_left === 1 ? "" : "s"} left · expires {formatClock(request.expires_at)}
            </span>
          </form>
          <div><button type="button" className="ghost" onClick={reset}>Cancel and start again</button></div>
        </div>
      )}

      {request && ENDED[request.status] && (
        <div className="notice warn" role="status">
          {ENDED[request.status]} <button type="button" className="ghost" onClick={reset}>Try again</button>
        </div>
      )}

      {demo.length > 0 && !request && (
        <details>
          <summary className="small">Demo: synthetic patients and their made-up NICs</summary>
          <table>
            <tbody>
              {demo.map((p) => (
                <tr key={p.patient_id}>
                  <td>{p.name}<div className="muted small mono">{p.patient_id}</div></td>
                  <td className="mono">{p.nic}</td>
                  <td><button type="button" className="tiny" onClick={() => { setNic(p.nic); ask(undefined, p.nic); }}>Use</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </div>
  );
}
