"use client";

import { useCallback, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { ApiError, api, formatTime, postJson } from "@/lib/api";
import type { Patient } from "@/lib/types";

interface Pending {
  request_id: string; purpose: string; scope: string[]; duration_hours: number; created_at: string; expires_at: string;
  organisation_name: string; organisation_kind: string; requester_name: string;
}
interface Grant {
  grant_id: string; purpose: string; scope: string[]; method: string; created_at: string; expires_at: string;
  revoked_at: string | null; organisation_name: string; live: boolean;
}
interface AccessEntry { at: string; action: string; note: string | null; organisation_name: string | null; actor_name: string | null; actor_role: string }

const SCOPE: Record<string, string> = {
  allergies: "Allergies", active_medications: "Current medicines", vitals: "Weight, height, blood type",
  history: "Medical history", past_prescriptions: "Past prescriptions",
};
const ACTION: Record<string, string> = {
  "patient.read": "Viewed your record", "patient.read_refused": "Tried to view your record without consent (refused)",
  "patient.admin_opened": "A PharmaLens administrator opened your record", "consent.requested": "Asked for access",
  "consent.granted": "Access given", "consent.denied": "Access declined", "consent.revoked": "Access stopped",
  "consent.code_rejected": "A wrong code was entered", "consent.cancelled": "Request withdrawn",
  "patient.allergies_recorded": "Added allergies to your record", "patient.medications_recorded": "Added current medicines to your record",
};

function MyRecord() {
  const [profile, setProfile] = useState<{ record: Patient; nic_masked: string | null } | null>(null);
  const [pending, setPending] = useState<Pending[]>([]);
  const [grants, setGrants] = useState<Grant[]>([]);
  const [log, setLog] = useState<AccessEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [choices, setChoices] = useState<Record<string, string[]>>({});

  const load = useCallback(() => {
    api<typeof profile>("/me/profile").then(setProfile).catch((err) => setError(err.message));
    api<Pending[]>("/me/consent/requests").then(setPending).catch(() => undefined);
    api<Grant[]>("/me/consent/grants").then(setGrants).catch(() => undefined);
    api<AccessEntry[]>("/me/access-log").then(setLog).catch(() => undefined);
  }, []);
  useEffect(() => {
    load();
    const timer = setInterval(() => api<Pending[]>("/me/consent/requests").then(setPending).catch(() => undefined), 4000);
    return () => clearInterval(timer);
  }, [load]);

  async function act(path: string, body: unknown = {}) {
    setError(null);
    try {
      await postJson(path, body);
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  const record = profile?.record;
  return (
    <div className="stack">
      <div>
        <h1>My health record</h1>
        <p className="muted">
          You decide which pharmacies and clinics can see your record, for how long, and you can stop access at any time.
          {profile?.nic_masked && <> NIC {profile.nic_masked}.</>} The PharmaLens mobile app will replace this page.
        </p>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}

      {pending.map((p) => {
        const chosen = choices[p.request_id] ?? p.scope;
        return (
          <section key={p.request_id} className="card stack" aria-label="Access request" style={{ borderColor: "var(--brand)" }}>
            <div>
              <h2 style={{ marginBottom: "0.2rem" }}>{p.organisation_name} is asking to see your record</h2>
              <p className="muted small" style={{ margin: 0 }}>
                {p.requester_name}, for {p.purpose === "dispense" ? "checking a prescription" : "a consultation"}, for {p.duration_hours} hours.
                Asked {formatTime(p.created_at)}.
              </p>
            </div>
            <fieldset>
              <legend>What to share</legend>
              {p.scope.map((s) => (
                <label key={s} className="choice">
                  <input type="checkbox" checked={chosen.includes(s)}
                    onChange={(e) => setChoices({ ...choices, [p.request_id]: e.target.checked ? [...chosen, s] : chosen.filter((x) => x !== s) })} />
                  {SCOPE[s] ?? s}
                </label>
              ))}
            </fieldset>
            <div className="row">
              <button className="primary" disabled={chosen.length === 0} onClick={() => act(`/me/consent/requests/${p.request_id}/approve`, { scope: chosen })}>Allow</button>
              <button onClick={() => act(`/me/consent/requests/${p.request_id}/deny`)}>Decline</button>
              <span className="muted small">Only allow this if you are at {p.organisation_name} now, or expect it.</span>
            </div>
          </section>
        );
      })}

      {record && (
        <section className="card">
          <h2>{record.name}</h2>
          <div className="patient-facts">
            <div>
              <strong>Allergies</strong>
              {record.allergies === null ? <div className="unknown">Not recorded yet</div>
                : record.allergies.length === 0 ? <div className="muted">None recorded</div>
                : <ul>{record.allergies.map((a) => <li key={a.substance}>{a.substance}{a.reaction ? ` (${a.reaction})` : ""}</li>)}</ul>}
            </div>
            <div>
              <strong>Current medicines</strong>
              {record.active_medications === null ? <div className="unknown">Not recorded yet</div>
                : record.active_medications.length === 0 ? <div className="muted">None recorded</div>
                : <ul>{record.active_medications.map((m, i) => <li key={i}>{[m.name, m.strength, m.dose, m.frequency].filter(Boolean).join(" ")}</li>)}</ul>}
            </div>
          </div>
          <p className="muted small" style={{ marginTop: "0.6rem" }}>
            {[record.age && `${record.age} years`, record.weight_kg && `${record.weight_kg} kg`, record.height_cm && `${record.height_cm} cm`, record.blood_type && `blood type ${record.blood_type}`].filter(Boolean).join(" · ")}
          </p>
        </section>
      )}

      <section className="card flush" aria-labelledby="grants-title">
        <div className="card-head"><h2 id="grants-title" style={{ margin: 0 }}>Who can see your record</h2></div>
        <table>
          <thead><tr><th>Pharmacy or clinic</th><th>What</th><th>Until</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {grants.length === 0 && <tr><td colSpan={4} className="muted">Nobody yet.</td></tr>}
            {grants.map((g) => (
              <tr key={g.grant_id}>
                <td><span className={`status-dot ${g.live ? "on" : ""}`} aria-hidden />{g.organisation_name}<div className="muted small">{g.purpose === "dispense" ? "Dispensing" : "Consultation"}</div></td>
                <td className="small">{g.scope.map((s) => SCOPE[s] ?? s).join(", ")}</td>
                <td className="small">{g.revoked_at ? `Stopped ${formatTime(g.revoked_at)}` : g.live ? formatTime(g.expires_at) : "Ended"}</td>
                <td>{g.live && <button className="tiny" onClick={() => act(`/me/consent/grants/${g.grant_id}/revoke`)}>Stop access</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="card flush" aria-labelledby="log-title">
        <div className="card-head"><h2 id="log-title" style={{ margin: 0 }}>Access history</h2></div>
        <table>
          <thead><tr><th>When</th><th>Who</th><th>What happened</th></tr></thead>
          <tbody>
            {log.length === 0 && <tr><td colSpan={3} className="muted">Nothing yet.</td></tr>}
            {log.map((e, i) => (
              <tr key={i}>
                <td className="small" style={{ whiteSpace: "nowrap" }}>{formatTime(e.at)}</td>
                <td>{e.organisation_name ?? (e.actor_role === "admin" ? "PharmaLens" : "—")}<div className="muted small">{e.actor_name ?? ""}</div></td>
                <td className="small">{ACTION[e.action] ?? e.action}{e.note && e.action === "patient.admin_opened" && <div className="muted">Reason: {e.note}</div>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

export default function Page() {
  return <Shell area="patient"><MyRecord /></Shell>;
}
