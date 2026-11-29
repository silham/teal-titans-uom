"use client";

import QRCode from "qrcode";
import { useCallback, useEffect, useState } from "react";
import AddEntryForm from "@/components/AddEntryForm";
import RecordEntries, { entryText, provenance } from "@/components/RecordEntries";
import Shell from "@/components/Shell";
import PageHead, { Stat } from "@/components/PageHead";
import { IconAudit, IconRecord, IconRx } from "@/components/icons";
import { EmptyRow } from "@/components/EmptyState";
import { SkeletonCard, SkeletonStatGrid, SkeletonTableRows } from "@/components/Skeleton";
import { ApiError, api, formatClock, formatTime, postJson } from "@/lib/api";
import { ERX_STATE, erxLineText } from "@/lib/labels";
import type { Dispense, Entry, EntryKind, ErxLine, ErxState, Patient } from "@/lib/types";

interface MyErx {
  e_prescription_id: string; doctor_name: string; clinic_name: string; issued_at: string; expires_at: string;
  state: ErxState; items: ErxLine[]; note: string | null; filled_at: string | null; filled_by_name: string | null;
  cancel_reason: string | null;
}
interface ErxCode { code: string; display: string; qr: string; expires_at: string }

/** E-prescriptions a doctor wrote for you, and a one-time code to show at the pharmacy (as in the app). */
function MyPrescriptions({ prescriptions, onChanged }: { prescriptions: MyErx[]; onChanged: () => void }) {
  const [shown, setShown] = useState<{ id: string; code: ErxCode; image: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function show(id: string) {
    setError(null);
    try {
      const code = await postJson<ErxCode>(`/me/prescriptions/${id}/code`, {});
      setShown({ id, code, image: await QRCode.toDataURL(code.qr, { margin: 1, width: 240, errorCorrectionLevel: "M" }) });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
      onChanged();
    }
  }

  if (prescriptions.length === 0) return null;
  return (
    <section className="card stack" aria-labelledby="erx-title">
      <div>
        <h2 id="erx-title" style={{ marginBottom: "0.2rem" }}>Prescriptions</h2>
        <p className="muted small" style={{ margin: 0 }}>
          Written for you by a doctor. At any pharmacy that uses PharmaLens, show the prescription&apos;s code. It works once, for 5 minutes; the pharmacy then asks to see your allergies, medicines and medical history, and you choose here.
        </p>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      {prescriptions.map((erx) => (
        <div key={erx.e_prescription_id} className="stack" style={{ borderTop: "1px solid var(--line)", paddingTop: "0.8rem" }}>
          <div className="spread">
            <div>
              <strong>{erx.doctor_name}</strong> <span className="muted small">· {erx.clinic_name} · {formatTime(erx.issued_at)}</span>
              <ul className="erx-lines">{erx.items.map((line) => <li key={line.line_no}>{erxLineText(line)}</li>)}</ul>
              {erx.note && <p className="small" style={{ margin: 0 }}>Note: {erx.note}</p>}
              <p className="muted small" style={{ margin: "0.3rem 0 0" }}>
                <span className={`pill ${ERX_STATE[erx.state].pill}`}>{ERX_STATE[erx.state].label}</span>{" "}
                {erx.state === "issued" && <>Can be filled until {formatTime(erx.expires_at)}.</>}
                {erx.state === "filled" && <>At {erx.filled_by_name}{erx.filled_at && `, ${formatTime(erx.filled_at)}`}.</>}
                {erx.state === "cancelled" && erx.cancel_reason && <>Doctor&apos;s reason: {erx.cancel_reason}</>}
              </p>
            </div>
            {erx.state === "issued" && <button type="button" className="primary" onClick={() => show(erx.e_prescription_id)}>Show at the pharmacy</button>}
          </div>
          {shown?.id === erx.e_prescription_id && (
            <div className="pair-box">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={shown.image} alt="One-time code for this prescription" />
              <div className="stack">
                <div><span className="muted small">Or read out this code:</span><div className="pair-code" style={{ fontSize: "1.3rem", letterSpacing: "0.12em" }}>{shown.code.display}</div></div>
                <p className="muted small" style={{ margin: 0 }}>Works once, until {formatClock(shown.code.expires_at)}.</p>
                <div><button type="button" className="ghost" onClick={() => setShown(null)}>Hide</button></div>
              </div>
            </div>
          )}
        </div>
      ))}
    </section>
  );
}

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
  "record.entry_added": "Added to your record", "record.entry_ended": "Removed an entry from your current record",
  "dispense.recorded": "Recorded the medicines it gave you",
  "erx.issued": "Wrote you a prescription", "erx.redeemed": "Opened your prescription with its code",
  "erx.cancelled": "Cancelled a prescription",
};
const OWN_KINDS: EntryKind[] = ["allergy", "medication", "condition", "vital", "no_known_allergies", "no_current_medications"];

function MyRecord() {
  const [profile, setProfile] = useState<{ record: Patient; entries: Entry[]; dispensed: Dispense[]; nic_masked: string | null } | null>(null);
  const [pending, setPending] = useState<Pending[]>([]);
  const [grants, setGrants] = useState<Grant[] | null>(null);
  const [log, setLog] = useState<AccessEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [choices, setChoices] = useState<Record<string, string[]>>({});
  const [prescriptions, setPrescriptions] = useState<MyErx[]>([]);

  const load = useCallback(() => {
    api<typeof profile>("/me/profile").then(setProfile).catch((err) => setError(err.message));
    api<Pending[]>("/me/consent/requests").then(setPending).catch(() => undefined);
    api<Grant[]>("/me/consent/grants").then(setGrants).catch(() => undefined);
    api<AccessEntry[]>("/me/access-log").then(setLog).catch(() => undefined);
    api<MyErx[]>("/me/prescriptions").then(setPrescriptions).catch(() => undefined);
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

  async function addEntry(kind: EntryKind, body: Record<string, string | number>) {
    await act("/me/entries", { kind, body });
  }

  function entryActions(entry: Entry) {
    if (entry.own || entry.kind === "medication") {
      const label = entry.kind === "medication" ? "No longer taking" : "Remove";
      return <span className="actions"><button className="tiny" onClick={() => {
        const reason = window.prompt(`${label}: “${entryText(entry)}”. Add a note if you like (optional).`, "");
        if (reason !== null) act(`/me/entries/${entry.entry_id}/end`, { reason });
      }}>{label}</button></span>;
    }
    if (entry.disputed_at) return null;
    return <span className="actions"><button className="tiny" onClick={() => {
      const note = window.prompt(`What is wrong with “${entryText(entry)}”? The pharmacy or doctor will see your note; a doctor can remove the entry.`);
      if (note) act(`/me/entries/${entry.entry_id}/dispute`, { note });
    }}>Dispute</button></span>;
  }

  const record = profile?.record;
  const current = profile?.entries.filter((e) => e.current) ?? [];
  const past = profile?.entries.filter((e) => !e.current) ?? [];
  return (
    <div className="stack">
      <PageHead
        icon={<IconRecord size={26} />}
        title="My health record"
        subtitle={`You decide which pharmacies and clinics can see your record, for how long, and you can stop access at any time.${profile?.nic_masked ? ` NIC ${profile.nic_masked}.` : ""} The PharmaLens mobile app will replace this page.`}
      />
      {!profile && !error ? <SkeletonStatGrid n={3} /> : (
        <div className="stat-row">
          <Stat icon={<IconRecord size={18} />} value={grants?.filter((g) => g.live).length ?? "—"} label="Can see your record" />
          <Stat icon={<IconAudit size={18} />} value={pending.length} label="Pending requests" />
          <Stat icon={<IconRx size={18} />} value={prescriptions.filter((p) => p.state === "issued").length} label="Active prescriptions" />
        </div>
      )}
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

      <MyPrescriptions prescriptions={prescriptions} onChanged={load} />

      {!profile && !error && <SkeletonCard lines={6} />}

      {record && profile && (
        <section className="card stack">
          <div>
            <h2 style={{ marginBottom: "0.2rem" }}>{record.name}</h2>
            <p className="muted small" style={{ margin: 0 }}>
              {[record.age && `${record.age} years`, record.sex].filter(Boolean).join(" · ")}
              {record.age || record.sex ? ". " : ""}Each entry shows who added it. You can stop a medicine you no longer take, and remove what you added yourself. If something a pharmacy or doctor added is wrong, dispute it: it stays visible to them, with your note, until a doctor removes it.
            </p>
          </div>
          <RecordEntries record={record} entries={current} viewer="patient" actions={entryActions} emptyText="Not recorded yet" />
          {past.length > 0 && (
            <details>
              <summary className="small">Earlier entries ({past.length})</summary>
              <ul className="entries history-list">
                {past.map((e) => (
                  <li key={e.entry_id} className="entry ended">
                    <div className="entry-main"><span>{entryText(e)}</span></div>
                    <div className="entry-meta">
                      {provenance(e, "patient")} · {formatTime(e.created_at)} ·{" "}
                      {e.status === "entered_in_error" ? "marked as entered in error" : e.status === "ended" ? `ended ${e.ended_at ? formatTime(e.ended_at) : ""}${e.ended_by_role ? ` by ${e.ended_by_role === "patient" ? "you" : `a ${e.ended_by_role}`}` : ""}` : "course finished"}
                      {e.end_reason && <> — {e.end_reason}</>}
                    </div>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}

      {record && <AddEntryForm kinds={OWN_KINDS} onAdd={addEntry} intro="Pharmacies and clinics you give consent to will see what you add, marked as added by you." />}

      {profile && profile.dispensed.length > 0 && (
        <section className="card flush" aria-labelledby="dispensed-title">
          <div className="card-head"><h2 id="dispensed-title" style={{ margin: 0 }}>Medicines dispensed to you</h2></div>
          <div className="table-scroll"><table>
            <thead><tr><th>When</th><th>Pharmacy</th><th>Medicines</th></tr></thead>
            <tbody>
              {profile.dispensed.map((d) => (
                <tr key={d.dispense_id}>
                  <td className="small" style={{ whiteSpace: "nowrap" }}>{formatTime(d.created_at)}</td>
                  <td>{d.organisation_name}</td>
                  <td className="small">{d.items.map((i) => [i.name, i.strength, i.dose, i.frequency, i.duration && `for ${i.duration}`].filter(Boolean).join(" ")).join("; ")}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </section>
      )}

      <section className="card flush" aria-labelledby="grants-title">
        <div className="card-head"><h2 id="grants-title" style={{ margin: 0 }}>Who can see your record</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>Pharmacy or clinic</th><th>What</th><th>Until</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {grants === null && !error && <SkeletonTableRows cols={4} rows={2} />}
            {grants?.length === 0 && <EmptyRow cols={4} title="Nobody can see your record yet" />}
            {grants?.map((g) => (
              <tr key={g.grant_id}>
                <td><span className={`status-dot ${g.live ? "on" : ""}`} aria-hidden />{g.organisation_name}<div className="muted small">{g.purpose === "dispense" ? "Dispensing" : "Consultation"}</div></td>
                <td className="small">{g.scope.map((s) => SCOPE[s] ?? s).join(", ")}</td>
                <td className="small">{g.revoked_at ? `Stopped ${formatTime(g.revoked_at)}` : g.live ? formatTime(g.expires_at) : "Ended"}</td>
                <td>{g.live && <button className="tiny" onClick={() => act(`/me/consent/grants/${g.grant_id}/revoke`)}>Stop access</button>}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>

      <section className="card flush" aria-labelledby="log-title">
        <div className="card-head"><h2 id="log-title" style={{ margin: 0 }}>Access history</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>When</th><th>Who</th><th>What happened</th></tr></thead>
          <tbody>
            {log === null && !error && <SkeletonTableRows cols={3} rows={3} />}
            {log?.length === 0 && <EmptyRow cols={3} title="No access recorded yet" />}
            {log?.map((e, i) => (
              <tr key={i}>
                <td className="small" style={{ whiteSpace: "nowrap" }}>{formatTime(e.at)}</td>
                <td>{e.organisation_name ?? (e.actor_role === "admin" ? "PharmaLens" : "—")}<div className="muted small">{e.actor_name ?? ""}</div></td>
                <td className="small">{ACTION[e.action] ?? e.action}{e.note && e.action === "patient.admin_opened" && <div className="muted">Reason: {e.note}</div>}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>
    </div>
  );
}

export default function Page() {
  return <Shell area="patient"><MyRecord /></Shell>;
}
