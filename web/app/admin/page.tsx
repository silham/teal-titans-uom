"use client";

import { useCallback, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import PageHead from "@/components/PageHead";
import { EmptyRow } from "@/components/EmptyState";
import { SkeletonStatGrid, SkeletonTableRows } from "@/components/Skeleton";
import { IconRegistrations } from "@/components/icons";
import { ApiError, api, formatTime, postJson } from "@/lib/api";

interface Member { account_id: string; email: string; display_name: string; roles: string[]; account_status: string }
interface PendingOrg {
  organisation_id: string; kind: string; name: string; licence_number: string; address: string | null; phone: string | null;
  created_at: string; members: Member[];
}
interface PendingLicence {
  licence_id: string; account_id: string; kind: string; number: string; created_at: string; has_document: boolean;
  display_name: string; email: string; account_status: string;
}
interface Org { organisation_id: string; kind: string; name: string; licence_number: string; status: string; status_reason: string | null; member_count: number; created_at: string }

const STATS: [string, string][] = [
  ["organisations_pending", "Organisations waiting"], ["licences_pending", "Registrations waiting"],
  ["organisations_verified", "Verified organisations"], ["organisations_suspended", "Suspended organisations"],
  ["patients_registered", "Patient accounts"], ["professionals", "Professional accounts"],
  ["prescriptions_7d", "Prescriptions, last 7 days"], ["consent_requests_7d", "Consent requests, last 7 days"],
  ["grants_live", "Consents in force"], ["admin_record_opens_30d", "Records opened by admins, 30 days"],
  ["alerts_open", "Open monitoring alerts"], ["pauses_live", "Members paused"],
];

function Registrations() {
  const [overview, setOverview] = useState<Record<string, number> | null>(null);
  const [pending, setPending] = useState<{ organisations: PendingOrg[]; licences: PendingLicence[] } | null>(null);
  const [orgs, setOrgs] = useState<Org[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Record<string, number>>("/admin/overview").then(setOverview).catch((err) => setError(err.message));
    api<typeof pending>("/admin/registrations").then(setPending).catch((err) => setError(err.message));
    api<Org[]>("/admin/organisations").then(setOrgs).catch((err) => setError(err.message));
  }, []);
  useEffect(load, [load]);

  async function review(path: string, action: string, needsReason: boolean, what: string) {
    const reason = needsReason ? window.prompt(`Reason for ${action === "reject" ? "rejecting" : "suspending"} ${what} (sent to them):`) : null;
    if (needsReason && !reason?.trim()) return;
    setError(null);
    try {
      await postJson(path, { action, reason });
      setNotice(`${what}: ${action} recorded.`);
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  return (
    <div className="stack">
      <PageHead
        icon={<IconRegistrations size={26} />}
        title="Administration"
        subtitle="Check pharmacy, clinic and professional registrations before they can ask for patient records. Every action here is recorded in the audit log."
      />
      {error && <div className="notice error" role="alert">{error}</div>}
      {notice && <div className="notice info" role="status">{notice}</div>}

      {!overview ? (!error && <SkeletonStatGrid n={STATS.length} className="stat-grid" />) : (
        <div className="stat-grid">
          {STATS.map(([key, label]) => (
            <div className="stat" key={key}><div className="value">{overview[key] ?? 0}</div><div className="label">{label}</div></div>
          ))}
        </div>
      )}

      <section className="card flush" aria-labelledby="orgs-title">
        <div className="card-head"><h2 id="orgs-title" style={{ margin: 0 }}>Organisations waiting for review</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>Organisation</th><th>Licence</th><th>Owner</th><th>Registered</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {pending === null && !error && <SkeletonTableRows cols={5} rows={2} />}
            {pending?.organisations.length === 0 && <EmptyRow cols={5} title="No organisations waiting" />}
            {pending?.organisations.map((o) => (
              <tr key={o.organisation_id}>
                <td>{o.name}<div className="muted small">{o.kind}{o.address ? ` · ${o.address}` : ""}</div></td>
                <td className="mono">{o.licence_number}</td>
                <td className="small">{o.members.map((m) => <div key={m.account_id}>{m.display_name} · {m.email}{m.account_status === "pending_email" ? " (email not confirmed)" : ""}</div>)}</td>
                <td className="small">{formatTime(o.created_at)}</td>
                <td className="row">
                  <button className="primary tiny" onClick={() => review(`/admin/organisations/${o.organisation_id}/review`, "approve", false, o.name)}>Approve</button>
                  <button className="tiny" onClick={() => review(`/admin/organisations/${o.organisation_id}/review`, "reject", true, o.name)}>Reject</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>

      <section className="card flush" aria-labelledby="lic-title">
        <div className="card-head"><h2 id="lic-title" style={{ margin: 0 }}>Professional registrations waiting for review</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>Person</th><th>Registration</th><th>Document</th><th>Submitted</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {pending === null && !error && <SkeletonTableRows cols={5} rows={2} />}
            {pending?.licences.length === 0 && <EmptyRow cols={5} title="No registrations waiting" />}
            {pending?.licences.map((l) => (
              <tr key={l.licence_id}>
                <td>{l.display_name}<div className="muted small">{l.email}</div></td>
                <td>{l.kind === "doctor" ? "Doctor (SLMC)" : "Pharmacist"}<div className="mono small">{l.number}</div></td>
                <td>{l.has_document ? <a href={`/api/admin/licences/${l.licence_id}/document`} target="_blank" rel="noreferrer">Open</a> : <span className="muted small">None uploaded</span>}</td>
                <td className="small">{formatTime(l.created_at)}</td>
                <td className="row">
                  <button className="primary tiny" onClick={() => review(`/admin/licences/${l.licence_id}/review`, "approve", false, l.display_name)}>Verify</button>
                  <button className="tiny" onClick={() => review(`/admin/licences/${l.licence_id}/review`, "reject", true, l.display_name)}>Reject</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>

      <section className="card flush" aria-labelledby="all-title">
        <div className="card-head"><h2 id="all-title" style={{ margin: 0 }}>All organisations</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>Organisation</th><th>Status</th><th>Members</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {orgs === null && !error && <SkeletonTableRows cols={4} rows={3} />}
            {orgs?.length === 0 && <EmptyRow cols={4} title="No organisations registered yet" />}
            {orgs?.map((o) => (
              <tr key={o.organisation_id}>
                <td>{o.name}<div className="muted small">{o.kind} · <span className="mono">{o.licence_number}</span></div></td>
                <td>{o.status}{o.status_reason && <div className="muted small">{o.status_reason}</div>}</td>
                <td>{o.member_count}</td>
                <td>
                  {o.status === "verified" && <button className="tiny" onClick={() => review(`/admin/organisations/${o.organisation_id}/review`, "suspend", true, o.name)}>Suspend</button>}
                  {o.status === "suspended" && <button className="tiny" onClick={() => review(`/admin/organisations/${o.organisation_id}/review`, "reinstate", false, o.name)}>Reinstate</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>
    </div>
  );
}

export default function Page() {
  return <Shell area="admin"><Registrations /></Shell>;
}
