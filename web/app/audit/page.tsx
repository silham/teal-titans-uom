"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api, formatTime } from "@/lib/api";
import type { AuditRow } from "@/lib/types";

function AuditLog() {
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<AuditRow[]>("/audit").then(setRows).catch((err) => setError(err.message));
  }, []);

  return (
    <div className="stack">
      <div>
        <h1>Audit log</h1>
        <p className="muted">The most recent 300 recorded actions, newest first. Entries cannot be edited or deleted.</p>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="card flush">
        <table>
          <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Prescription</th><th>Details</th></tr></thead>
          <tbody>
            {rows === null && !error && <tr><td colSpan={5} className="muted">Loading…</td></tr>}
            {rows?.map((row) => (
              <tr key={row.id}>
                <td className="small" style={{ whiteSpace: "nowrap" }}>{formatTime(row.at)}</td>
                <td>{row.actor_id}<div className="muted small">{row.actor_role}</div></td>
                <td className="mono">{row.action}</td>
                <td>{row.prescription_id ? <Link className="mono" href={`/rx/${row.prescription_id}`}>{row.prescription_id}</Link> : <span className="muted">—</span>}</td>
                <td className="small">
                  {[row.entity, row.reason_code && `reason: ${row.reason_code}`, row.note && `note: ${row.note}`].filter(Boolean).join(" · ") || <span className="muted">—</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function Page() {
  return <Shell><AuditLog /></Shell>;
}
