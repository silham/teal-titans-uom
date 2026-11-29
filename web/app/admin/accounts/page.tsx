"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import Shell, { useSession } from "@/components/Shell";
import { EmptyRow } from "@/components/EmptyState";
import PageHead from "@/components/PageHead";
import { SkeletonTableRows } from "@/components/Skeleton";
import { IconAccounts } from "@/components/icons";
import { ApiError, api, formatTime, postJson } from "@/lib/api";
import type { Patient } from "@/lib/types";

interface Account {
  account_id: string; email: string; display_name: string; kind: string; status: string; status_reason: string | null;
  created_at: string; last_login_at: string | null; email_verified: boolean; patient_id: string | null;
  memberships: { organisation_id: string; name: string; roles: string[]; status: string }[];
}

function Accounts() {
  const { user } = useSession();
  const wanted = useSearchParams().get("q") ?? "";
  const [query, setQuery] = useState(wanted);
  useEffect(() => { setQuery(wanted); }, [wanted]);
  const [kind, setKind] = useState("");
  const [rows, setRows] = useState<Account[] | null>(null);
  const [opened, setOpened] = useState<{ account: Account; record: Patient } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const params = new URLSearchParams({ q: query, ...(kind ? { kind } : {}) });
    api<Account[]>(`/admin/accounts?${params}`).then(setRows).catch((err) => setError(err.message));
  }, [query, kind]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);

  async function setStatus(account: Account, action: "suspend" | "reinstate") {
    const reason = action === "suspend" ? window.prompt(`Why suspend ${account.display_name}? They are signed out everywhere at once.`) : null;
    if (action === "suspend" && !reason?.trim()) return;
    try {
      await postJson(`/admin/accounts/${account.account_id}/status`, { action, reason });
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  async function openRecord(account: Account) {
    const reason = window.prompt(
      `Opening ${account.display_name}'s clinical record is recorded in the audit log and the patient is told by email.\n\nReason (at least 15 characters, e.g. a support ticket):`);
    if (!reason) return;
    try {
      const reply = await postJson<{ record: Patient }>(`/admin/patients/${account.patient_id}/open`, { reason });
      setOpened({ account, record: reply.record });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  return (
    <div className="stack">
      <PageHead icon={<IconAccounts size={26} />} title="Accounts"
        subtitle="Every patient, professional and administrator account. Clinical records are not shown here; opening one needs a reason and is reported to the patient." />
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="row">
        <div className="grow" style={{ maxWidth: 360 }}>
          <label htmlFor="q">Search by name, email or account id</label>
          <input id="q" type="text" value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
        <div>
          <label htmlFor="kind">Kind</label>
          <select id="kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">All</option><option value="patient">Patients</option>
            <option value="professional">Professionals</option><option value="admin">Administrators</option>
          </select>
        </div>
      </div>

      {opened && (
        <div className="card stack" role="region" aria-label="Opened record">
          <div className="spread">
            <h2>{opened.account.display_name}: clinical record</h2>
            <button className="ghost" onClick={() => setOpened(null)}>Close</button>
          </div>
          <p className="small muted">This view was recorded in the audit log.</p>
          <p className="small">
            Allergies: {opened.record.allergies === null ? "not known" : opened.record.allergies.map((a) => a.substance).join(", ") || "none"} ·
            Current medicines: {opened.record.active_medications === null ? "not known" : opened.record.active_medications.map((m) => m.name).join(", ") || "none"}
          </p>
        </div>
      )}

      <div className="card flush table-scroll">
        <table>
          <thead><tr><th>Account</th><th>Kind</th><th>Organisations</th><th>Status</th><th>Last sign-in</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {rows === null && !error && <SkeletonTableRows cols={6} />}
            {rows?.length === 0 && <EmptyRow cols={6} icon={<IconAccounts size={22} />} title="No accounts match" />}
            {rows?.map((a) => (
              <tr key={a.account_id}>
                <td>{a.display_name}<div className="muted small">{a.email}</div></td>
                <td>{a.kind}</td>
                <td className="small">{a.memberships.length ? a.memberships.map((m) => <div key={m.organisation_id}>{m.name} ({m.roles.join(", ")}){m.status === "removed" ? " — removed" : ""}</div>) : <span className="muted">—</span>}</td>
                <td className="small">{a.status}{a.status_reason && <div className="muted">{a.status_reason}</div>}{!a.email_verified && <div className="muted">email not confirmed</div>}</td>
                <td className="small">{a.last_login_at ? formatTime(a.last_login_at) : <span className="muted">never</span>}</td>
                <td className="row">
                  {a.account_id !== user.account_id && a.status !== "suspended" && <button className="tiny" onClick={() => setStatus(a, "suspend")}>Suspend</button>}
                  {a.status === "suspended" && <button className="tiny" onClick={() => setStatus(a, "reinstate")}>Reinstate</button>}
                  {a.patient_id && <button className="tiny" onClick={() => openRecord(a)}>Open record…</button>}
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
  return <Shell area="admin"><Suspense><Accounts /></Suspense></Shell>;
}
