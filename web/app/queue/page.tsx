"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import Shell, { useSession } from "@/components/Shell";
import PageHead, { Stat } from "@/components/PageHead";
import { OutcomeBadge, StatusPill } from "@/components/Badges";
import IncomingScans from "@/components/IncomingScans";
import { IconNewRx, IconQueue } from "@/components/icons";
import { EmptyRow } from "@/components/EmptyState";
import { SkeletonStatGrid, SkeletonTableRows } from "@/components/Skeleton";
import { api, formatTime } from "@/lib/api";
import type { QueueRow } from "@/lib/types";

const FILTERS: { key: string; label: string; statuses: string[] }[] = [
  { key: "open", label: "Open", statuses: ["processing", "awaiting_confirmation", "screening", "awaiting_decision"] },
  { key: "confirm", label: "Needs staff confirmation", statuses: ["awaiting_confirmation"] },
  { key: "decide", label: "Needs pharmacist decision", statuses: ["awaiting_decision"] },
  { key: "done", label: "Completed", statuses: ["approved", "approved_with_override", "escalated"] },
  { key: "all", label: "All", statuses: [] },
];

function Queue() {
  const { user } = useSession();
  const router = useRouter();
  const [filter, setFilter] = useState(user.role === "pharmacist" ? "decide" : "open");
  const [all, setAll] = useState<QueueRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api<QueueRow[]>("/prescriptions")
      .then((data) => { setAll(data); setError(null); })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 4000);
    return () => clearInterval(timer);
  }, [load]);

  const counts = useMemo(() => {
    const c: Record<string, number> = { open: 0, confirm: 0, decide: 0, done: 0, all: all?.length ?? 0 };
    for (const r of all ?? []) for (const f of FILTERS) if (f.key !== "all" && f.statuses.includes(r.status)) c[f.key]++;
    return c;
  }, [all]);

  const rows = useMemo(() => {
    const f = FILTERS.find((x) => x.key === filter);
    if (!f || f.statuses.length === 0) return all;
    return all?.filter((r) => f.statuses.includes(r.status)) ?? [];
  }, [all, filter]);

  return (
    <div className="stack">
      <PageHead
        icon={<IconQueue size={26} />}
        title="Prescription queue"
        subtitle="Most severe open alerts are shown per prescription. Open one to confirm, review or decide."
        actions={<Link href="/new" className="button primary"><IconNewRx size={17} /> New prescription</Link>}
      />

      {all === null && !error ? <SkeletonStatGrid n={4} /> : (
        <div className="stat-row">
          <Stat icon={<IconQueue size={18} />} value={counts.open} label="Open" />
          <Stat value={counts.confirm} label="Needs confirmation" />
          <Stat value={counts.decide} label="Needs decision" />
          <Stat value={counts.done} label="Completed" />
        </div>
      )}

      <IncomingScans />

      <div className="tabs" role="tablist" aria-label="Filter queue">
        {FILTERS.map((f) => (
          <button key={f.key} role="tab" aria-selected={filter === f.key} className={filter === f.key ? "active" : ""}
            onClick={() => setFilter(f.key)}>
            {f.label}{f.key !== "all" && counts[f.key] ? ` (${counts[f.key]})` : ""}
          </button>
        ))}
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="card flush table-scroll">
        <table>
          <thead>
            <tr><th>Prescription</th><th>Patient</th><th>Status</th><th>Result</th><th>Lines</th><th>Created</th></tr>
          </thead>
          <tbody>
            {all === null && !error && <SkeletonTableRows cols={6} />}
            {rows?.length === 0 && (
              <EmptyRow cols={6} icon={<IconQueue size={22} />} title={filter === "all" ? "No prescriptions yet" : "Nothing in this list"}
                hint="Start with “New prescription”." />
            )}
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
