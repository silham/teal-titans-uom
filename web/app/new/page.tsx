"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Shell, { useSession } from "@/components/Shell";
import { ApiError, api, postForm } from "@/lib/api";
import type { PatientRow } from "@/lib/types";

interface TypedLine { drug_name: string; strength: string; form: string; dose: string; frequency: string; duration: string }
const EMPTY: TypedLine = { drug_name: "", strength: "", form: "", dose: "", frequency: "", duration: "" };
const COLUMNS: { key: keyof TypedLine; label: string; placeholder: string }[] = [
  { key: "drug_name", label: "Medicine", placeholder: "Amoxil" },
  { key: "strength", label: "Strength", placeholder: "500 mg" },
  { key: "form", label: "Form", placeholder: "capsule" },
  { key: "dose", label: "Dose", placeholder: "1" },
  { key: "frequency", label: "Frequency", placeholder: "TDS" },
  { key: "duration", label: "Duration", placeholder: "5 days" },
];

function NewPrescription() {
  const router = useRouter();
  const { meta } = useSession();
  const [patients, setPatients] = useState<PatientRow[]>([]);
  const [patientId, setPatientId] = useState("");
  const [mode, setMode] = useState<"image" | "typed">("image");
  const [file, setFile] = useState<File | null>(null);
  const [lines, setLines] = useState<TypedLine[]>([{ ...EMPTY }]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [samples, setSamples] = useState<{ name: string; description: string }[]>([]);
  const [sampleName, setSampleName] = useState("");

  useEffect(() => {
    api<PatientRow[]>("/patients").then(setPatients).catch((err) => setError(err.message));
    api<{ name: string; description: string }[]>("/samples").then(setSamples).catch(() => undefined);
  }, []);

  async function useSample(name: string) {
    setSampleName(name);
    if (!name) { setFile(null); return; }
    try {
      const response = await fetch(`/api/samples/${encodeURIComponent(name)}`, { credentials: "same-origin" });
      if (!response.ok) throw new Error("Could not load the sample.");
      setFile(new File([await response.blob()], name, { type: "image/png" }));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const patient = patients.find((p) => p.patient_id === patientId);
  const filledLines = lines.filter((l) => l.drug_name.trim());
  const ready = Boolean(patientId) && (mode === "image" ? Boolean(file) : filledLines.length > 0);

  function updateLine(index: number, key: keyof TypedLine, value: string) {
    setLines((current) => current.map((line, i) => (i === index ? { ...line, [key]: value } : line)));
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.set("patient_id", patientId);
    if (mode === "image" && file) form.set("image", file);
    else form.set("items", JSON.stringify(filledLines));
    try {
      const created = await postForm<{ prescription_id: string }>("/prescriptions", form);
      router.push(`/rx/${created.prescription_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={submit}>
      <div>
        <h1>New prescription</h1>
        <p className="muted">Choose the patient, then upload a photo of the prescription or type it in.</p>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}

      <div className="card stack">
        <div>
          <label htmlFor="patient">Patient (synthetic)</label>
          <select id="patient" value={patientId} onChange={(e) => setPatientId(e.target.value)} required>
            <option value="">Select a patient…</option>
            {patients.map((p) => (
              <option key={p.patient_id} value={p.patient_id}>
                {p.name} ({p.patient_id}{p.age ? `, ${p.age}` : ""}{p.sex ? ` ${p.sex}` : ""})
              </option>
            ))}
          </select>
        </div>
        {patient && (
          <p className="small muted" style={{ margin: 0 }}>
            Allergies: {patient.allergies_known ? `${patient.allergy_count} recorded` : <span className="unknown">not recorded</span>}
            {" · "}
            Current medicines: {patient.medications_known ? `${patient.medication_count} recorded` : <span className="unknown">not recorded</span>}
          </p>
        )}
      </div>

      <div className="card stack">
        <div className="tabs" role="tablist" aria-label="How to enter the prescription" style={{ marginBottom: 0 }}>
          <button type="button" role="tab" aria-selected={mode === "image"} className={mode === "image" ? "active" : ""} onClick={() => setMode("image")}>Upload image</button>
          <button type="button" role="tab" aria-selected={mode === "typed"} className={mode === "typed" ? "active" : ""} onClick={() => setMode("typed")}>Type it in</button>
        </div>

        {mode === "image" ? (
          <div className="stack">
            <div>
              <label htmlFor="image">Prescription image (PNG, JPEG or WebP, up to 12 MB)</label>
              <input id="image" type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => { setSampleName(""); setFile(e.target.files?.[0] ?? null); }} />
            </div>
            {samples.length > 0 && (
              <div>
                <label htmlFor="sample">Or use a bundled synthetic sample</label>
                <select id="sample" value={sampleName} onChange={(e) => useSample(e.target.value)}>
                  <option value="">Choose a sample…</option>
                  {samples.map((s) => <option key={s.name} value={s.name}>{s.name}: {s.description}</option>)}
                </select>
                {sampleName && file && <p className="muted small" style={{ margin: "0.3rem 0 0" }}>Sample {sampleName} selected.</p>}
              </div>
            )}
            {meta?.extractor === "mock" ? (
              <div className="notice info">
                Offline demo reader: it recognises the bundled sample prescriptions listed above. For any other image you will be asked to type the lines in. No image leaves this server.
              </div>
            ) : (
              <div className="notice warn">
                The image will be sent to an external AI service ({meta?.extractor}) to be read. Upload synthetic prescriptions only, never a real patient&apos;s.
              </div>
            )}
          </div>
        ) : (
          <div>
            <div style={{ overflowX: "auto" }}>
              <table>
                <thead>
                  <tr><th>#</th>{COLUMNS.map((c) => <th key={c.key}>{c.label}</th>)}<th aria-label="Remove" /></tr>
                </thead>
                <tbody>
                  {lines.map((line, index) => (
                    <tr key={index}>
                      <td>{index + 1}</td>
                      {COLUMNS.map((c) => (
                        <td key={c.key} style={{ minWidth: c.key === "drug_name" ? 170 : 105 }}>
                          <input type="text" aria-label={`${c.label}, line ${index + 1}`} placeholder={c.placeholder}
                            value={line[c.key]} onChange={(e) => updateLine(index, c.key, e.target.value)} />
                        </td>
                      ))}
                      <td>
                        <button type="button" className="ghost" disabled={lines.length === 1}
                          onClick={() => setLines((current) => current.filter((_, i) => i !== index))}>Remove</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <button type="button" className="ghost" onClick={() => setLines((current) => [...current, { ...EMPTY }])}>+ Add a line</button>
          </div>
        )}
      </div>

      <div className="row">
        <button className="primary" type="submit" disabled={!ready || busy}>{busy ? "Starting…" : "Start safety review"}</button>
        <span className="muted small">The review pauses for your confirmation before any rule is applied to uncertain text.</span>
      </div>
    </form>
  );
}

export default function Page() {
  return <Shell><NewPrescription /></Shell>;
}
