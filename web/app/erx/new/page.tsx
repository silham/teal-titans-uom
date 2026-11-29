"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import FindingCard from "@/components/FindingCard";
import Shell from "@/components/Shell";
import { Skeleton } from "@/components/Skeleton";
import { ApiError, api, postJson } from "@/lib/api";
import { SCOPE_LABEL } from "@/lib/labels";
import type { ClinicErx, Finding } from "@/lib/types";
import PageHead from "@/components/PageHead";
import { IconRx } from "@/components/icons";

interface Consented { patient_id: string; name: string; grant_id: string; scope: string[]; expires_at: string }
interface Drug { catalogue_id: string; brand_names: string[]; active_ingredients: string; strength: string; form: string }
interface Line { drug_name: string; strength: string; form: string; dose: string; frequency: string; duration: string; as_needed: boolean }
interface Problem { line_no: number; field: string; reason: string; message: string }
interface Checked {
  problems: Problem[];
  screening: { outcome: "alert" | "requires_review" | "no_alert"; findings: Finding[] };
  needs_acknowledgement: string[]; record_scope: string[];
}

const EMPTY: Line = { drug_name: "", strength: "", form: "", dose: "", frequency: "", duration: "", as_needed: false };
const FIELDS: { key: Exclude<keyof Line, "as_needed" | "drug_name">; label: string; placeholder: string; width: number }[] = [
  { key: "strength", label: "Strength", placeholder: "500 mg", width: 100 },
  { key: "form", label: "Form", placeholder: "capsule", width: 100 },
  { key: "dose", label: "Dose", placeholder: "1", width: 70 },
  { key: "frequency", label: "How often", placeholder: "three times a day", width: 150 },
  { key: "duration", label: "For", placeholder: "5 days", width: 90 },
];
const VALIDITY = [7, 14, 30, 60, 90];

/** Medicine name with suggestions from the verified catalogue; picking one fills strength and form. */
function MedicinePicker({ line, index, onPick, onType }: {
  line: Line; index: number; onPick: (drug: Drug) => void; onType: (value: string) => void;
}) {
  const [options, setOptions] = useState<Drug[]>([]);
  const [open, setOpen] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  function type(value: string) {
    onType(value);
    if (timer.current) clearTimeout(timer.current);
    if (value.trim().length < 2) { setOptions([]); return; }
    timer.current = setTimeout(() => {
      api<Drug[]>(`/drugs?q=${encodeURIComponent(value.trim())}`).then((found) => { setOptions(found); setOpen(true); })
        .catch(() => setOptions([]));
    }, 200);
  }

  return (
    <div className="picker">
      <input type="text" aria-label={`Medicine, line ${index + 1}`} placeholder="Start typing a medicine" value={line.drug_name}
        autoComplete="off" onChange={(e) => type(e.target.value)} onFocus={() => setOpen(options.length > 0)}
        onBlur={() => setTimeout(() => setOpen(false), 150)} />
      {open && options.length > 0 && (
        <ul className="picker-list" role="listbox" aria-label="Medicines in the catalogue">
          {options.map((drug) => (
            <li key={drug.catalogue_id}>
              <button type="button" role="option" aria-selected={false} onMouseDown={(e) => e.preventDefault()}
                onClick={() => { onPick(drug); setOpen(false); }}>
                <strong>{drug.brand_names[0]}</strong> {drug.strength} {drug.form}
                <span className="muted small"> · {drug.active_ingredients}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function WritePrescription() {
  const router = useRouter();
  const [patients, setPatients] = useState<Consented[] | null>(null);
  const [patientId, setPatientId] = useState("");
  const [lines, setLines] = useState<Line[]>([{ ...EMPTY }]);
  const [note, setNote] = useState("");
  const [days, setDays] = useState(30);
  const [checked, setChecked] = useState<Checked | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const wanted = new URLSearchParams(window.location.search).get("patient");
    api<Consented[]>("/records").then((rows) => {
      setPatients(rows);
      if (wanted && rows.some((r) => r.patient_id === wanted)) setPatientId(wanted);
      else if (rows.length === 1) setPatientId(rows[0].patient_id);
    }).catch((err) => { setError(err.message); setPatients([]); });
  }, []);

  const patient = patients?.find((p) => p.patient_id === patientId) ?? null;
  const filled = lines.filter((l) => l.drug_name.trim());
  const items = filled.map((l) => Object.fromEntries(Object.entries(l).map(([k, v]) => [k, typeof v === "string" ? v.trim() || null : v])));

  // Any change after a check means it has to be checked again before signing.
  function edit(next: Line[]) {
    setLines(next);
    setChecked(null);
    setProblems([]);
  }
  function update(index: number, change: Partial<Line>) {
    edit(lines.map((line, i) => (i === index ? { ...line, ...change } : line)));
  }

  async function check() {
    setBusy(true);
    setError(null);
    setProblems([]);
    try {
      setChecked(await postJson<Checked>("/erx/check", { patient_id: patientId, items }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
    setBusy(false);
  }

  async function sign() {
    setBusy(true);
    setError(null);
    setProblems([]);
    try {
      const created = await postJson<ClinicErx>("/erx", {
        patient_id: patientId, items, note: note.trim() || null, valid_days: days,
        acknowledgements: (checked?.needs_acknowledgement ?? []).map((id) => ({ finding_id: id, reason: reasons[id] ?? "" })),
      });
      router.push(`/erx/${created.e_prescription_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
      if (err instanceof ApiError) setProblems(err.problems);
      setBusy(false);
    }
  }

  const lineProblems = (index: number) => checked?.problems.filter((p) => p.line_no === index + 1) ?? [];
  const answered = (checked?.needs_acknowledgement ?? []).every((id) => (reasons[id] ?? "").trim().length >= 10);
  const canSign = Boolean(checked && checked.problems.length === 0 && answered && !busy);
  const findings = checked?.screening.findings ?? [];

  return (
    <div className="stack">
      <div>
        <p className="small" style={{ margin: 0 }}><Link href="/erx">← Prescriptions</Link></p>
        <PageHead icon={<IconRx size={26} />} title="Write a prescription"
          subtitle="It is checked against the patient's record as your consultation consent shows it, then signed with your verified registration. The patient shows it at a pharmacy with a one-time code from their app." />
      </div>
      {error && (
        <div className="notice error" role="alert">
          {error}
          {problems.length > 0 && <ul style={{ margin: "0.4rem 0 0" }}>{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        </div>
      )}

      <section className="card stack" aria-labelledby="patient-title">
        <h2 id="patient-title" style={{ margin: 0 }}>Patient</h2>
        {patients === null ? <div style={{ maxWidth: 420 }} aria-busy="true"><span className="sr-only">Loading…</span><Skeleton height={38} /></div> : patients.length === 0 ? (
          <p className="muted" style={{ margin: 0 }}>
            No patient has given your clinic consultation consent that is still in force. Ask for it under <Link href="/records">Patients</Link>.
          </p>
        ) : (
          <div style={{ maxWidth: 420 }}>
            <label htmlFor="patient">Patient with consultation consent</label>
            <select id="patient" value={patientId} onChange={(e) => { setPatientId(e.target.value); setChecked(null); }}>
              <option value="">Choose…</option>
              {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>{p.name}</option>)}
            </select>
            {patient && (
              <p className="muted small">
                Checked against: {patient.scope.map((s) => SCOPE_LABEL[s] ?? s).join(", ")}.
                {!patient.scope.includes("allergies") && " Allergies are not shared with your clinic, so allergy checks cannot run."}
              </p>
            )}
          </div>
        )}
      </section>

      <section className="card stack" aria-labelledby="lines-title">
        <h2 id="lines-title" style={{ margin: 0 }}>Medicines</h2>
        <p className="muted small" style={{ margin: 0 }}>Pick each medicine from the verified catalogue, and write directions out in full: a pharmacy cannot change these lines.</p>
        <div style={{ overflowX: "auto" }}>
          <table>
            <thead><tr><th>#</th><th>Medicine</th>{FIELDS.map((f) => <th key={f.key}>{f.label}</th>)}<th>When needed</th><th aria-label="Remove" /></tr></thead>
            <tbody>
              {lines.map((line, index) => (
                <tr key={index} className={lineProblems(index).length ? "has-problem" : undefined}>
                  <td>{index + 1}</td>
                  <td style={{ minWidth: 200 }}>
                    <MedicinePicker line={line} index={index} onType={(value) => update(index, { drug_name: value })}
                      onPick={(drug) => update(index, { drug_name: drug.brand_names[0], strength: drug.strength, form: drug.form })} />
                    {lineProblems(index).map((p) => <div key={p.field + p.reason} className="field-problem">{p.message.replace(/^Line \d+: /, "")}</div>)}
                  </td>
                  {FIELDS.map((f) => (
                    <td key={f.key} style={{ minWidth: f.width }}>
                      <input type="text" aria-label={`${f.label}, line ${index + 1}`} placeholder={f.placeholder} value={line[f.key]}
                        onChange={(e) => update(index, { [f.key]: e.target.value })} />
                    </td>
                  ))}
                  <td style={{ textAlign: "center" }}>
                    <input type="checkbox" aria-label={`When needed, line ${index + 1}`} checked={line.as_needed}
                      onChange={(e) => update(index, { as_needed: e.target.checked })} />
                  </td>
                  <td><button type="button" className="ghost" disabled={lines.length === 1}
                    onClick={() => edit(lines.filter((_, i) => i !== index))}>Remove</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div><button type="button" className="ghost" onClick={() => edit([...lines, { ...EMPTY }])}>+ Add a medicine</button></div>
        <div className="form-grid">
          <div>
            <label htmlFor="note">Note to the pharmacist (optional)</label>
            <textarea id="note" rows={2} maxLength={500} value={note} onChange={(e) => { setNote(e.target.value); }} />
          </div>
          <div>
            <label htmlFor="days">Can be filled for</label>
            <select id="days" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {VALIDITY.map((d) => <option key={d} value={d}>{d} days</option>)}
            </select>
          </div>
        </div>
        <div className="row">
          <button type="button" onClick={check} disabled={!patientId || filled.length === 0 || busy}>
            {busy && !checked ? "Checking…" : checked ? "Check again" : "Check"}
          </button>
          <span className="muted small">{!patientId ? "Choose the patient first." : filled.length === 0 ? "Add at least one medicine." : "Checks the lines and screens them against the record."}</span>
        </div>
      </section>

      {checked && (
        <section className="card stack" aria-labelledby="check-title">
          <h2 id="check-title" style={{ margin: 0 }}>Check</h2>
          {checked.problems.length > 0 && (
            <div className="notice warn" role="status">
              Fix the lines marked above, then check again.
            </div>
          )}
          {checked.problems.length === 0 && findings.length === 0 && (
            <div className="notice info" role="status">No problems found against the shared record. You can sign.</div>
          )}
          {findings.map((finding) => (
            <div key={finding.finding_id} className="stack">
              <FindingCard finding={finding} image={null} />
              {checked.needs_acknowledgement.includes(finding.finding_id) && (
                <div>
                  <label htmlFor={`ack-${finding.finding_id}`}>Why you still prescribe it (the pharmacist will not see this)</label>
                  <textarea id={`ack-${finding.finding_id}`} rows={2} maxLength={500} value={reasons[finding.finding_id] ?? ""}
                    onChange={(e) => setReasons({ ...reasons, [finding.finding_id]: e.target.value })} />
                  {(reasons[finding.finding_id] ?? "").trim().length < 10 && <p className="muted small" style={{ margin: 0 }}>At least 10 characters, or change the prescription.</p>}
                </div>
              )}
            </div>
          ))}
          <div className="row">
            <button type="button" className="primary" onClick={sign} disabled={!canSign}>{busy ? "Signing…" : "Sign and send to the patient"}</button>
            <span className="muted small">Signed as you, with your verified registration. It cannot be changed afterwards, only cancelled.</span>
          </div>
        </section>
      )}
    </div>
  );
}

export default function Page() {
  return <Shell><WritePrescription /></Shell>;
}
