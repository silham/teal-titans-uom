"use client";

import { useCallback, useEffect, useState } from "react";
import Shell, { useSession } from "@/components/Shell";
import PageHead from "@/components/PageHead";
import { SkeletonCard, SkeletonTableRows } from "@/components/Skeleton";
import { IconTeam } from "@/components/icons";
import { ApiError, api, formatTime, postForm, postJson } from "@/lib/api";

interface Licence { licence_id?: string; kind: string; number: string; status: string; status_reason?: string | null }
interface Member {
  account_id: string; email: string; display_name: string; account_status: string; roles: string[];
  created_at: string; licences: Licence[];
}
interface Current {
  organisation: { organisation_id: string; name: string; kind: string; licence_number: string; status: string; status_reason: string | null };
  my_roles: string[]; my_licences: Licence[];
}

const STATUS_TEXT: Record<string, string> = {
  pending: "Waiting for administrator review", verified: "Verified", rejected: "Not approved", suspended: "Suspended",
  invited: "Invitation sent", active: "Active",
};

function Team() {
  const { user } = useSession();
  const [current, setCurrent] = useState<Current | null>(null);
  const [members, setMembers] = useState<Member[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [form, setForm] = useState({ email: "", display_name: "", role: "staff", registration_number: "" });
  const isOwner = user.roles.includes("owner");
  const clinic = user.organisation?.kind === "clinic";

  const load = useCallback(() => {
    api<Current>("/organisations/current").then(setCurrent).catch((err) => setError(err.message));
    if (isOwner) api<Member[]>("/organisations/current/members").then(setMembers).catch(() => setMembers([]));
  }, [isOwner]);
  useEffect(load, [load]);

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const reply = await postJson<{ invited: boolean; note: string | null }>("/organisations/current/members", {
        email: form.email, display_name: form.display_name, roles: [form.role],
        registration_number: form.registration_number || null,
      });
      setNotice(`${form.display_name} was added. ${reply.invited ? "They will get an email with a code to set their password." : "They already had an account and can switch to this organisation."} ${reply.note ?? ""}`);
      setForm({ email: "", display_name: "", role: "staff", registration_number: "" });
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  async function remove(member: Member) {
    if (!window.confirm(`Remove ${member.display_name} from ${user.organisation?.name}? They will lose access at once.`)) return;
    try {
      await api(`/organisations/current/members/${member.account_id}`, { method: "DELETE" });
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  const professionalRole = clinic ? "doctor" : "pharmacist";
  const myClinicalRole = user.roles.find((r) => r === "pharmacist" || r === "doctor");
  const needsRegistration = myClinicalRole && !current?.my_licences.some((l) => l.kind === myClinicalRole && (l.status === "verified" || l.status === "pending"));

  async function submitLicence(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const data = new FormData(event.currentTarget);
    data.set("kind", myClinicalRole ?? "");
    const file = data.get("licence_document");
    if (file instanceof File && file.size === 0) data.delete("licence_document");
    try {
      await postForm("/organisations/current/licence", data);
      setNotice("Your registration was sent for review.");
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }
  return (
    <div className="stack">
      <PageHead icon={<IconTeam size={26} />} title={current?.organisation.name ?? user.organisation?.name ?? "Your organisation"}
        subtitle={current ? [
          current.organisation.kind === "pharmacy" ? "Pharmacy" : "Clinic",
          `licence ${current.organisation.licence_number}`,
          STATUS_TEXT[current.organisation.status] + (current.organisation.status_reason ? ` (${current.organisation.status_reason})` : ""),
        ].join(" · ") : undefined} />
      {error && <div className="notice error" role="alert">{error}</div>}
      {notice && <div className="notice info" role="status">{notice}</div>}

      {!current && !error && <SkeletonCard />}

      {current && (current.my_licences.length > 0 || needsRegistration) && (
        <section className="card stack">
          <h2>Your professional registration</h2>
          {current.my_licences.map((l) => (
            <p key={l.number} style={{ margin: 0 }}>
              {l.kind === "doctor" ? "Doctor" : "Pharmacist"} · <span className="mono">{l.number}</span> · <strong>{STATUS_TEXT[l.status] ?? l.status}</strong>
              {l.status_reason && <> ({l.status_reason})</>}
            </p>
          ))}
          {needsRegistration && (
            <form className="stack" onSubmit={submitLicence}>
              <p className="muted small" style={{ margin: 0 }}>
                Send your {myClinicalRole === "doctor" ? "SLMC" : "pharmacist"} registration for review. Until it is verified you cannot ask for patient records or make decisions.
              </p>
              <div className="form-grid">
                <div><label htmlFor="lic-number">Registration number</label><input id="lic-number" name="number" type="text" required minLength={2} /></div>
                <div><label htmlFor="lic-doc">Document (PDF, PNG or JPEG)</label><input id="lic-doc" name="licence_document" type="file" accept="application/pdf,image/png,image/jpeg" /></div>
              </div>
              <div><button type="submit" className="primary">Send for review</button></div>
            </form>
          )}
        </section>
      )}

      {isOwner && (
        <>
          <section className="card flush" aria-labelledby="members-title">
            <div className="card-head"><h2 id="members-title" style={{ margin: 0 }}>Team</h2></div>
            <div className="table-scroll"><table>
              <thead><tr><th>Name</th><th>Roles</th><th>Registration</th><th>Status</th><th aria-label="Actions" /></tr></thead>
              <tbody>
                {members === null && <SkeletonTableRows cols={5} rows={3} />}
                {members?.map((m) => (
                  <tr key={m.account_id}>
                    <td>{m.display_name}<div className="muted small">{m.email}</div></td>
                    <td>{m.roles.join(", ")}</td>
                    <td className="small">{m.licences.length ? m.licences.map((l) => `${l.number} (${STATUS_TEXT[l.status] ?? l.status})`).join(", ") : <span className="muted">—</span>}</td>
                    <td className="small">{STATUS_TEXT[m.account_status] ?? m.account_status}<div className="muted">since {formatTime(m.created_at)}</div></td>
                    <td>{m.account_id !== user.account_id && <button className="ghost" onClick={() => remove(m)}>Remove</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </section>

          <form className="card stack" onSubmit={add}>
            <h2>Add a team member</h2>
            <div className="form-grid">
              <div><label htmlFor="m-name">Full name</label><input id="m-name" type="text" required minLength={2} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></div>
              <div><label htmlFor="m-email">Email</label><input id="m-email" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
              <div>
                <label htmlFor="m-role">Role</label>
                <select id="m-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                  <option value="staff">Counter staff (uploads and confirms prescriptions)</option>
                  <option value={professionalRole}>{clinic ? "Doctor" : "Pharmacist (reviews alerts and decides)"}</option>
                  <option value="owner">Owner (manages the team)</option>
                </select>
              </div>
              {form.role === professionalRole && (
                <div>
                  <label htmlFor="m-reg">{clinic ? "SLMC registration number" : "Pharmacist registration number"}</label>
                  <input id="m-reg" type="text" required value={form.registration_number} onChange={(e) => setForm({ ...form, registration_number: e.target.value })} />
                </div>
              )}
            </div>
            {form.role === professionalRole && <p className="muted small" style={{ margin: 0 }}>An administrator verifies the registration before this person can ask for patient records or make decisions.</p>}
            <div><button className="primary" type="submit">Add member</button></div>
          </form>
        </>
      )}
    </div>
  );
}

export default function Page() {
  return <Shell><Team /></Shell>;
}
