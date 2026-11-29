"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import AddEntryForm from "@/components/AddEntryForm";
import RecordEntries, { entryText, type Section } from "@/components/RecordEntries";
import Shell, { useSession } from "@/components/Shell";
import { PageSkeleton } from "@/components/Skeleton";
import { ApiError, api, formatTime, postJson } from "@/lib/api";
import { SCOPE_LABEL } from "@/lib/labels";
import type { Dispense, Entry, EntryKind, Patient } from "@/lib/types";
import { EmptyRow } from "@/components/EmptyState";
import PageHead from "@/components/PageHead";
import { IconPatients } from "@/components/icons";

interface RecordView {
  patient: Patient; entries: Entry[]; dispensed: Dispense[] | null;
  grant: { grant_id: string; purpose: string; scope: string[]; expires_at: string; method: string };
  can: { add: EntryKind[]; end: boolean };
}

function PatientRecord({ id }: { id: string }) {
  const { user } = useSession();
  const [view, setView] = useState<RecordView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const clinic = user.organisation?.kind === "clinic";

  const load = useCallback(() => {
    api<RecordView>(`/records/${id}`).then((v) => { setView(v); setError(null); }).catch((err) => setError(err.message));
  }, [id]);
  useEffect(load, [load]);

  async function add(kind: EntryKind, body: Record<string, string | number>) {
    setError(null);
    setNotice(null);
    try {
      await postJson(`/records/${id}/entries`, { kind, body });
      setNotice("Added. The patient has been told, and can see who added it.");
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  async function end(entry: Entry) {
    const reason = window.prompt(`Remove “${entryText(entry)}” from the current record?\n\nGive the clinical reason. It is kept with the entry, and the patient is told.`);
    if (!reason) return;
    setError(null);
    try {
      await postJson(`/records/${id}/entries/${entry.entry_id}/end`, { reason });
      setNotice("Removed from the current record. The entry stays in the record's history.");
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  if (error && !view) {
    return (
      <div className="stack">
        <p className="small" style={{ margin: 0 }}><Link href="/records">← Patients</Link></p>
        <div className="notice error" role="alert">{error}</div>
      </div>
    );
  }
  if (!view) return <PageSkeleton detail />;

  const { patient, grant } = view;
  const sections = grant.scope.filter((s): s is Section => ["allergies", "active_medications", "history", "vitals"].includes(s));
  return (
    <div className="stack">
      <div>
        <p className="small" style={{ margin: 0 }}><Link href="/records">← Patients</Link></p>
        <PageHead icon={<IconPatients size={26} />}
          title={<>{patient.name} <span className="muted small">{[patient.age && `${patient.age} y`, patient.sex].filter(Boolean).join(" · ")}</span></>}
          actions={clinic && user.roles.includes("doctor") ? (
            <Link className="button primary" href={`/erx/new?patient=${encodeURIComponent(id)}`}>Write a prescription</Link>
          ) : undefined}
          subtitle={<>
            Shared with {user.organisation?.name} for {grant.purpose === "consult" ? "consultation" : "dispensing"}: {grant.scope.map((s) => SCOPE_LABEL[s] ?? s).join(", ")}, until {formatTime(grant.expires_at)}.
            Opening this record was logged, and the patient can see it.
          </>} />
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      {notice && <div className="notice info" role="status">{notice}</div>}

      <section className="card stack">
        <RecordEntries record={patient} entries={view.entries} viewer="professional" sections={sections}
          actions={view.can.end ? (entry) => <span className="actions"><button className="tiny" onClick={() => end(entry)}>Remove</button></span> : undefined} />
        <p className="muted small" style={{ margin: 0 }}>
          Entries from other pharmacies and clinics show only what kind of source added them. A disputed entry still counts in safety checks until a doctor removes it.
        </p>
      </section>

      <AddEntryForm kinds={view.can.add} onAdd={add}
        intro={clinic ? "Entries you add are marked as recorded by a doctor at your clinic. The patient is told and can dispute them."
          : "A pharmacy can add allergies and current medicines the patient tells you about. It cannot remove anything; the patient or a doctor can."} />

      {view.dispensed && (
        <section className="card flush" aria-labelledby="dispensed-title">
          <div className="card-head"><h2 id="dispensed-title" style={{ margin: 0 }}>Dispensed</h2></div>
          <div className="table-scroll"><table>
            <thead><tr><th>When</th><th>Medicines</th><th>Where</th></tr></thead>
            <tbody>
              {view.dispensed.length === 0 && <EmptyRow cols={3} title="Nothing dispensed through PharmaLens yet" />}
              {view.dispensed.map((d) => (
                <tr key={d.dispense_id}>
                  <td className="small" style={{ whiteSpace: "nowrap" }}>{formatTime(d.created_at)}</td>
                  <td className="small">{d.items.map((i) => [i.name, i.strength, i.dose, i.frequency, i.duration && `for ${i.duration}`].filter(Boolean).join(" ")).join("; ")}</td>
                  <td className="small">{d.own_organisation ? d.organisation_name : "Another pharmacy"}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </section>
      )}
    </div>
  );
}

export default function Page() {
  const params = useParams<{ id: string }>();
  return <Shell><PatientRecord id={params.id} /></Shell>;
}
