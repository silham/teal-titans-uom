"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import ConsentLookup from "@/components/ConsentLookup";
import Shell, { useSession } from "@/components/Shell";
import PageHead, { Stat } from "@/components/PageHead";
import { IconPatients } from "@/components/icons";
import { EmptyRow } from "@/components/EmptyState";
import { SkeletonStatGrid, SkeletonTableRows } from "@/components/Skeleton";
import { api, formatTime } from "@/lib/api";
import { SCOPE_LABEL } from "@/lib/labels";
import type { ConsentRequest } from "@/lib/types";

interface Consented { patient_id: string; name: string; grant_id: string; purpose: string; scope: string[]; expires_at: string; method: string }

const DURATIONS: [number, string][] = [[24, "24 hours"], [24 * 7, "7 days"], [24 * 30, "30 days"], [24 * 90, "90 days"]];

function Patients() {
  const { user } = useSession();
  const router = useRouter();
  const clinic = user.organisation?.kind === "clinic";
  const [rows, setRows] = useState<Consented[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scope, setScope] = useState<string[]>(["allergies", "active_medications", "history"]);
  const [hours, setHours] = useState(24 * 30);

  useEffect(() => {
    api<Consented[]>("/records").then(setRows).catch((err) => { setError(err.message); setRows([]); });
  }, []);

  const approved = useCallback((request: ConsentRequest) => {
    if (request.patient) router.push(`/records/${request.patient.patient_id}`);
  }, [router]);

  return (
    <div className="stack">
      <PageHead
        icon={<IconPatients size={26} />}
        title="Patients"
        subtitle={`Patients who have given ${clinic ? "your clinic consent for consultation" : "your pharmacy consent"} that is still in force. There is no way to search or browse other patients. Each time you open a record it is logged, and the patient can see it.`}
      />
      {rows === null ? <SkeletonStatGrid n={1} /> : (
        <div className="stat-row">
          <Stat icon={<IconPatients size={18} />} value={rows.length} label="Consent in force" />
        </div>
      )}
      {error && <div className="notice error" role="alert">{error}</div>}

      <section className="card stack" aria-labelledby="ask-title">
        <div>
          <h2 id="ask-title" style={{ marginBottom: "0.2rem" }}>Ask a patient for access</h2>
          <p className="muted small" style={{ margin: 0 }}>
            Enter the patient&apos;s NIC number. They approve in the PharmaLens app, choosing what to share, or read you the code from their email.
          </p>
        </div>
        {clinic && (
          <div className="form-grid">
            <fieldset>
              <legend>What to ask for</legend>
              {Object.entries(SCOPE_LABEL).map(([key, label]) => (
                <label key={key} className="choice">
                  <input type="checkbox" checked={scope.includes(key)}
                    onChange={(e) => setScope(e.target.checked ? [...scope, key] : scope.filter((s) => s !== key))} />
                  {label}
                </label>
              ))}
            </fieldset>
            <div>
              <label htmlFor="duration">For how long</label>
              <select id="duration" value={hours} onChange={(e) => setHours(Number(e.target.value))}>
                {DURATIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
              <p className="muted small">Ask only for what the consultation needs. The patient can share less, and can stop access at any time.</p>
            </div>
          </div>
        )}
        {(!clinic || scope.length > 0) && (
          <ConsentLookup key={clinic ? `${scope.join(",")}-${hours}` : "dispense"} purpose={clinic ? "consult" : "dispense"}
            scope={clinic ? scope : undefined} durationHours={clinic ? hours : undefined} onApproved={approved} />
        )}
      </section>

      <section className="card flush" aria-labelledby="list-title">
        <div className="card-head"><h2 id="list-title" style={{ margin: 0 }}>Consent in force</h2></div>
        <table>
          <thead><tr><th>Patient</th><th>Shared</th><th>Until</th><th aria-label="Open" /></tr></thead>
          <tbody>
            {rows === null && <SkeletonTableRows cols={4} rows={3} />}
            {rows?.length === 0 && <EmptyRow cols={4} icon={<IconPatients size={22} />} title="No consent in force" hint="Ask a patient for access above." />}
            {rows?.map((r) => (
              <tr key={r.grant_id}>
                <td>{r.name}<div className="muted small">{r.method === "demo" ? "Standing demo consent" : r.method === "otp" ? "Code given in person" : "Approved in the app"}</div></td>
                <td className="small">{r.scope.map((s) => SCOPE_LABEL[s] ?? s).join(", ")}</td>
                <td className="small">{formatTime(r.expires_at)}</td>
                <td><Link className="button" href={`/records/${r.patient_id}`}>Open record</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

export default function Page() {
  return <Shell><Patients /></Shell>;
}
