"use client";

import { useState } from "react";
import type { EntryKind } from "@/lib/types";

const KIND_LABEL: Record<EntryKind, string> = {
  allergy: "Allergy", medication: "Current medicine", condition: "Condition", vital: "Measurement",
  no_known_allergies: "No known allergies", no_current_medications: "Takes no medicines",
};
const FIELDS: Partial<Record<EntryKind, { key: string; label: string; placeholder: string; required?: boolean }[]>> = {
  allergy: [{ key: "substance", label: "Substance", placeholder: "Penicillin", required: true },
    { key: "reaction", label: "Reaction", placeholder: "rash" }],
  medication: [{ key: "name", label: "Medicine", placeholder: "Metformin", required: true },
    { key: "strength", label: "Strength", placeholder: "500 mg" }, { key: "dose", label: "Dose", placeholder: "1" },
    { key: "frequency", label: "How often", placeholder: "BD" }],
  condition: [{ key: "name", label: "Condition", placeholder: "Asthma", required: true },
    { key: "note", label: "Note", placeholder: "since childhood" }],
};

/** Add one entry to a patient's record. */
export default function AddEntryForm({ kinds, onAdd, intro }: {
  kinds: EntryKind[]; onAdd: (kind: EntryKind, body: Record<string, string | number>) => Promise<void>; intro?: string;
}) {
  const [kind, setKind] = useState<EntryKind>(kinds[0]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [measure, setMeasure] = useState("weight_kg");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    const body: Record<string, string | number> = {};
    if (kind === "vital") {
      body.measure = measure;
      body.value = measure === "blood_type" ? values.value ?? "" : Number(values.value);
    } else {
      for (const field of FIELDS[kind] ?? []) if (values[field.key]?.trim()) body[field.key] = values[field.key].trim();
    }
    try {
      await onAdd(kind, body);
      setValues({});
    } finally {
      setBusy(false);
    }
  }

  if (kinds.length === 0) return null;
  return (
    <form className="card stack" onSubmit={submit}>
      <h2>Add to the record</h2>
      {intro && <p className="muted small" style={{ margin: 0 }}>{intro}</p>}
      <div className="form-grid">
        <div>
          <label htmlFor="entry-kind">What</label>
          <select id="entry-kind" value={kind} onChange={(e) => { setKind(e.target.value as EntryKind); setValues({}); }}>
            {kinds.map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
          </select>
        </div>
        {(FIELDS[kind] ?? []).map((field) => (
          <div key={field.key}>
            <label htmlFor={`entry-${field.key}`}>{field.label}</label>
            <input id={`entry-${field.key}`} type="text" maxLength={200} placeholder={field.placeholder} required={field.required}
              value={values[field.key] ?? ""} onChange={(e) => setValues({ ...values, [field.key]: e.target.value })} />
          </div>
        ))}
        {kind === "vital" && (
          <>
            <div>
              <label htmlFor="entry-measure">Measurement</label>
              <select id="entry-measure" value={measure} onChange={(e) => { setMeasure(e.target.value); setValues({}); }}>
                <option value="weight_kg">Weight (kg)</option><option value="height_cm">Height (cm)</option><option value="blood_type">Blood type</option>
              </select>
            </div>
            <div>
              <label htmlFor="entry-value">Value</label>
              {measure === "blood_type" ? (
                <select id="entry-value" required value={values.value ?? ""} onChange={(e) => setValues({ value: e.target.value })}>
                  <option value="">Choose…</option>
                  {["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((b) => <option key={b}>{b}</option>)}
                </select>
              ) : (
                <input id="entry-value" type="number" step="0.1" required value={values.value ?? ""} onChange={(e) => setValues({ value: e.target.value })} />
              )}
            </div>
          </>
        )}
      </div>
      <div><button className="primary" type="submit" disabled={busy}>{busy ? "Adding…" : "Add"}</button></div>
    </form>
  );
}
