"use client";

import { useCallback, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { EmptyRow } from "@/components/EmptyState";
import PageHead from "@/components/PageHead";
import { SkeletonTableRows } from "@/components/Skeleton";
import { IconAudit } from "@/components/icons";
import { api, formatTime } from "@/lib/api";
import type { AuditRow } from "@/lib/types";

const FIELDS: { key: string; label: string; placeholder: string }[] = [
  { key: "action", label: "Action starts with", placeholder: "consent. or patient.read" },
  { key: "organisation_id", label: "Organisation id", placeholder: "org_…" },
  { key: "patient_id", label: "Patient id", placeholder: "pt_…" },
  { key: "actor_id", label: "Who (account id)", placeholder: "acc_… or staff" },
];

function PlatformAudit() {
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const params = new URLSearchParams(Object.entries(filters).filter(([, v]) => v.trim()));
    api<AuditRow[]>(`/admin/audit?${params}`).then(setRows).catch((err) => setError(err.message));
  }, [filters]);
  useEffect(() => { const t = setTimeout(load, 300); return () => clearTimeout(t); }, [load]);

  return (
    <div className="stack">
      <PageHead icon={<IconAudit size={26} />} title="Platform audit log"
        subtitle="Every recorded action across all organisations, newest first. Entries cannot be edited or deleted, including by administrators." />
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="form-grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(12rem, 1fr))" }}>
        {FIELDS.map((f) => (
          <div key={f.key}>
            <label htmlFor={f.key}>{f.label}</label>
            <input id={f.key} type="text" placeholder={f.placeholder} value={filters[f.key] ?? ""}
              onChange={(e) => setFilters({ ...filters, [f.key]: e.target.value })} />
          </div>
        ))}
      </div>
      <div className="card flush table-scroll">
        <table>
          <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Organisation / patient</th><th>Details</th></tr></thead>
          <tbody>
            {rows === null && !error && <SkeletonTableRows cols={5} rows={8} />}
            {rows?.length === 0 && <EmptyRow cols={5} title="No matching entries" hint="Change or clear the filters above." />}
            {rows?.map((row) => (
              <tr key={row.id}>
                <td className="small" style={{ whiteSpace: "nowrap" }}>{formatTime(row.at)}</td>
                <td>{row.actor_id}<div className="muted small">{row.actor_role}</div></td>
                <td className="mono">{row.action}</td>
                <td className="small mono">{[row.organisation_id, row.patient_id].filter(Boolean).join(" · ") || <span className="muted">—</span>}</td>
                <td className="small">
                  {[row.prescription_id, row.entity, row.reason_code && `reason: ${row.reason_code}`, row.note,
                    row.after && JSON.stringify(row.after)].filter(Boolean).join(" · ") || <span className="muted">—</span>}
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
  return <Shell area="admin"><PlatformAudit /></Shell>;
}
