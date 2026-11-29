"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import PageHead, { Stat } from "@/components/PageHead";
import { IconRx } from "@/components/icons";
import { EmptyRow } from "@/components/EmptyState";
import { SkeletonStatGrid, SkeletonTableRows } from "@/components/Skeleton";
import { api, formatTime } from "@/lib/api";
import { ERX_STATE, erxLineText } from "@/lib/labels";
import type { ClinicErxRow } from "@/lib/types";

/** The clinic's e-prescriptions, newest first, with the pharmacists' decisions that came back. */
function Prescriptions() {
  const [rows, setRows] = useState<ClinicErxRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<ClinicErxRow[]>("/erx").then(setRows).catch((err) => { setError(err.message); setRows([]); });
  }, []);

  return (
    <div className="stack">
      <PageHead
        icon={<IconRx size={26} />}
        title="Prescriptions"
        subtitle="E-prescriptions written at your clinic. The patient shows a one-time code from their app at any pharmacy that uses PharmaLens; each can be filled once. What the pharmacist decides comes back here."
        actions={<Link className="button primary" href="/erx/new"><IconRx size={17} /> Write a prescription</Link>}
      />
      {rows === null ? <SkeletonStatGrid n={3} /> : (
        <div className="stat-row">
          <Stat icon={<IconRx size={18} />} value={rows.length} label="Written here" />
          <Stat value={rows.filter((r) => r.state === "issued").length} label="Awaiting fill" />
          <Stat value={rows.reduce((n, r) => n + r.unseen_outcomes, 0)} label="New decisions" />
        </div>
      )}
      {error && <div className="notice error" role="alert">{error}</div>}

      <section className="card flush" aria-labelledby="erx-title">
        <div className="card-head"><h2 id="erx-title" style={{ margin: 0 }}>Written here</h2></div>
        <table>
          <thead><tr><th>Patient</th><th>Medicines</th><th>Written</th><th>Status</th><th aria-label="Open" /></tr></thead>
          <tbody>
            {rows === null && <SkeletonTableRows cols={5} />}
            {rows?.length === 0 && <EmptyRow cols={5} icon={<IconRx size={22} />} title="No e-prescriptions yet" hint="Open a patient who has given your clinic consent, then write one." />}
            {rows?.map((r) => (
              <tr key={r.e_prescription_id}>
                <td>{r.patient_name}<div className="muted small">by {r.doctor_name}</div></td>
                <td className="small">{r.items.map(erxLineText).join("; ")}</td>
                <td className="small" style={{ whiteSpace: "nowrap" }}>{formatTime(r.issued_at)}</td>
                <td>
                  <span className={`pill ${ERX_STATE[r.state].pill}`}>{ERX_STATE[r.state].label}</span>
                  {r.filled_by_name && <div className="muted small">at {r.filled_by_name}</div>}
                  {r.unseen_outcomes > 0 && <div className="small"><strong>{r.unseen_outcomes} new decision{r.unseen_outcomes === 1 ? "" : "s"}</strong></div>}
                </td>
                <td><Link className="button" href={`/erx/${r.e_prescription_id}`}>Open</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

export default function Page() {
  return <Shell><Prescriptions /></Shell>;
}
