"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import Shell, { useSession } from "@/components/Shell";
import { OutcomeBadge, StatusPill } from "@/components/Badges";
import IncomingScans from "@/components/IncomingScans";
import { api, formatTime } from "@/lib/api";
import type { QueueRow } from "@/lib/types";

const FILTERS: { key: string; label: string; statuses: string }[] = [
  { key: "open", label: "Open", statuses: "processing,awaiting_confirmation,screening,awaiting_decision" },
  { key: "confirm", label: "Needs staff confirmation", statuses: "awaiting_confirmation" },
  { key: "decide", label: "Needs pharmacist decision", statuses: "awaiting_decision" },
  { key: "done", label: "Completed", statuses: "approved,approved_with_override,escalated" },
  { key: "all", label: "All", statuses: "" },
];

function Queue() {
  const { user } = useSession();
  const router = useRouter();
  const [filter, setFilter] = useState(user.role === "pharmacist" ? "decide" : "open");
  const [rows, setRows] = useState<QueueRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const statuses = FILTERS.find((f) => f.key === filter)?.statuses ?? "";
    api<QueueRow[]>(`/prescriptions${statuses ? `?status=${statuses}` : ""}`)
      .then((data) => { setRows(data); setError(null); })
      .catch((err) => setError(err.message));
  }, [filter]);

  useEffect(() => {
    load();
    const timer = setInterval(load, 4000);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <div className="stack">
      <div className="spread">
        <div>
          <h1>Prescription queue</h1>
          <p className="muted">Most severe open alerts are shown per prescription. Open one to confirm, review or decide.</p>
        </div>
        <Link href="/new" className="button primary">New prescription</Link>
      </div>
      <IncomingScans />
      <div className="tabs" role="tablist" aria-label="Filter queue">
        {FILTERS.map((f) => (
          <button key={f.key} role="tab" aria-selected={filter === f.key} className={filter === f.key ? "active" : ""}
            onClick={() => { setRows(null); setFilter(f.key); }}>
            {f.label}
          </button>
        ))}
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="card flush">
        <table>
          <thead>
            <tr><th>Prescription</th><th>Patient</th><th>Status</th><th>Result</th><th>Lines</th><th>Created</th></tr>
          </thead>
          <tbody>
            {rows === null && <tr><td colSpan={6} className="muted">Loading…</td></tr>}
            {rows?.length === 0 && <tr><td colSpan={6} className="muted">Nothing here. Start with “New prescription”.</td></tr>}
            {rows?.map((row) => (
              <tr key={row.prescription_id} className="clickable" onClick={() => router.push(`/rx/${row.prescription_id}`)}>
                <td>
                  <Link href={`/rx/${row.prescription_id}`} className="mono" onClick={(e) => e.stopPropagation()}>{row.prescription_id}</Link>
                  <div className="muted small">{row.entry_mode === "image" ? "From image" : row.e_prescription_id ? "E-prescription" : "Typed entry"} by {row.created_by}</div>
                </td>
                <td>
                  {row.patient_name ?? <span className="muted">Not identified</span>}
                  <div className="muted small">{row.patient_id ? "Record shared with consent" : "No record used"}</div>
                </td>
                <td><StatusPill status={row.status} /></td>
                <td>
                  <OutcomeBadge outcome={row.outcome} rank={row.top_severity_rank} />
                  {(row.alert_count > 0 || row.review_count > 0) && (
                    <div className="muted small">
                      {row.alert_count} alert{row.alert_count === 1 ? "" : "s"}
                      {row.review_count > 0 && `, ${row.review_count} to review`}
                    </div>
                  )}
                </td>
                <td>{row.item_count}</td>
                <td className="small">{formatTime(row.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function Page() {
  return <Shell><Queue /></Shell>;
}
