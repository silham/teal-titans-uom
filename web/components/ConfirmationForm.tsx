"use client";

import { useMemo, useState } from "react";
import { ApiError, postJson } from "@/lib/api";
import type { Detail, ExtractedItem, Item, ItemField } from "@/lib/types";
import { ITEM_FIELDS } from "@/lib/types";

const FIELD_LABEL: Record<ItemField, string> = {
  drug_name: "Medicine", strength: "Strength", form: "Form", dose: "Dose", frequency: "Frequency", duration: "Duration", route: "Route", timing: "Timing (food, time of day)",
};

const REASON_TEXT: Record<string, string> = {
  always_confirm_drug: "Always confirm the medicine",
  always_confirm_strength: "Always confirm the strength",
  error_prone_abbreviation: "Error-prone abbreviation",
  unknown_abbreviation: "Not understood",
  illegible: "Hard to read",
  missing_required: "Missing",
  not_in_catalogue: "Not in the verified catalogue",
  lookalike_drug: "Similar to another medicine",
  strength_not_available: "Unusual strength for this medicine",
  runs_disagree: "Readings disagreed",
  low_ocr_confidence: "Low reading confidence",
  inferred_from_form: "Inferred, not written",
  model_flagged: "Flagged by the reader",
};

interface Row {
  line_no: number;
  values: Record<ItemField, string>;
  raw: Record<ItemField, string | null>;
  reasons: Record<ItemField, string[]>;
  item: Item | null;
}

type ContextChoice = "unknown" | "none" | "list";

function toRow(item: Item): Row {
  const source: ExtractedItem = item.confirmed ?? item.extracted;
  const flags: ExtractedItem = item.extracted;
  const values = {} as Row["values"], raw = {} as Row["raw"], reasons = {} as Row["reasons"];
  for (const name of ITEM_FIELDS) {
    const value = source[name]?.value;
    values[name] = typeof value === "string" ? value : "";
    raw[name] = flags[name]?.raw_text ?? null;
    // After a re-ask the stored reading carries the fresh flags; otherwise the original ones.
    reasons[name] = (item.confirmed ? source[name] : flags[name])?.review_reasons ?? [];
  }
  return { line_no: item.line_no, values, raw, reasons, item };
}

function blankRow(lineNo: number): Row {
  const empty = Object.fromEntries(ITEM_FIELDS.map((f) => [f, ""])) as Row["values"];
  const none = Object.fromEntries(ITEM_FIELDS.map((f) => [f, null])) as Row["raw"];
  const reasons = Object.fromEntries(ITEM_FIELDS.map((f) => [f, [] as string[]])) as Row["reasons"];
  return { line_no: lineNo, values: empty, raw: none, reasons, item: null };
}

export default function ConfirmationForm({ detail, onDone }: { detail: Detail; onDone: () => void }) {
  const { prescription, items, patient } = detail;
  // An e-prescription's lines are the doctor's: only the questions about the patient are answered here.
  const signed = Boolean(detail.e_prescription);
  const [rows, setRows] = useState<Row[]>(() => (items.length ? items.map(toRow) : [blankRow(1)]));
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [allergyChoice, setAllergyChoice] = useState<ContextChoice>("unknown");
  const [allergyText, setAllergyText] = useState("");
  const [medChoice, setMedChoice] = useState<ContextChoice>("unknown");
  const [medText, setMedText] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<ApiError | Error | null>(null);
  const [busy, setBusy] = useState(false);

  const asks = new Set(prescription.context_requests.map((r) => r.key));
  const key = (row: Row, field: ItemField) => `${row.line_no}:${field}`;

  const outstanding = useMemo(
    () => rows.flatMap((row) => ITEM_FIELDS.filter((f) => row.reasons[f].length > 0 && !checked.has(key(row, f))).map((f) => key(row, f))),
    [rows, checked],
  );
  const missingName = rows.some((row) => !row.values.drug_name.trim());

  function mark(keys: string[]) {
    setChecked((current) => new Set([...current, ...keys]));
  }

  function edit(row: Row, field: ItemField, value: string) {
    setRows((current) => current.map((r) => (r.line_no === row.line_no ? { ...r, values: { ...r.values, [field]: value } } : r)));
    mark([key(row, field)]); // typing a value is confirming it
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const body: Record<string, unknown> = {
      items: rows.map((row) => ({
        line_no: row.line_no,
        ...Object.fromEntries(ITEM_FIELDS.map((f) => [f, row.values[f].trim() || null])),
      })),
      note: note.trim() || null,
    };
    if (asks.has("allergies") && allergyChoice !== "unknown") {
      body.allergies = allergyChoice === "none" ? [] : allergyText.split("\n").map((s) => s.trim()).filter(Boolean).map((substance) => ({ substance }));
    }
    if (asks.has("active_medications") && medChoice !== "unknown") {
      body.active_medications = medChoice === "none" ? [] : medText.split("\n").map((s) => s.trim()).filter(Boolean).map((line) => {
        const [name, strength, dose, frequency] = line.split(",").map((part) => part.trim());
        return { name, strength: strength || null, dose: dose || null, frequency: frequency || null };
      });
    }
    try {
      await postJson(`/prescriptions/${prescription.prescription_id}/confirmation`, body);
      onDone();
    } catch (err) {
      setError(err as Error);
      setBusy(false);
    }
  }

  const unreadable = prescription.extraction?.unreadable_regions ?? [];

  return (
    <form className="stack" onSubmit={submit}>
      <div>
        <h2>{signed ? "Before the safety review" : "Confirm what was read"}</h2>
        <p className="muted">
          {signed
            ? "These lines were signed by the doctor and cannot be changed here. Answer the questions about the patient below; if a line is wrong, escalate it to the prescriber after the review."
            : "Highlighted fields need a person to check them against the prescription. Click “Correct” if the value matches, or type the right value. Safety rules run only on what you confirm here."}
        </p>
      </div>
      {prescription.confirmation_note && <div className="notice warn" role="alert">{prescription.confirmation_note}</div>}
      {unreadable.map((text) => <div className="notice warn" key={text}>{text}</div>)}
      {error && (
        <div className="notice error" role="alert">
          {error.message}
          {error instanceof ApiError && error.problems.length > 0 && <ul>{error.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        </div>
      )}

      <div>
        {rows.map((row) => {
          const flaggedHere = ITEM_FIELDS.filter((f) => row.reasons[f].length > 0);
          const reconciled = row.item?.reconciled;
          const nameUnchanged = reconciled && row.values.drug_name.trim().toLowerCase() === (reconciled.name_as_read ?? "").trim().toLowerCase();
          return (
            <div className="line-block" key={row.line_no}>
              <div className="spread">
                <div>
                  <div className="line-title">Line {row.line_no}</div>
                  {reconciled && nameUnchanged && (
                    <div className="line-sub">
                      {reconciled.match === "exact" && <>Catalogue match: <strong>{reconciled.subject}</strong> ({reconciled.drug_class})</>}
                      {reconciled.match === "fuzzy" && <>Possible match by similar spelling: <strong>{reconciled.subject}</strong>. Check the name.</>}
                      {reconciled.match === "unresolved" && <>No match in the verified catalogue.</>}
                    </div>
                  )}
                </div>
                <div className="row">
                  {flaggedHere.length > 0 && (
                    <button type="button" className="tiny" onClick={() => mark(flaggedHere.map((f) => key(row, f)))}>All correct on this line</button>
                  )}
                  {!signed && (
                    <button type="button" className="ghost tiny" disabled={rows.length === 1}
                      onClick={() => setRows((current) => current.filter((r) => r.line_no !== row.line_no))}>Remove line</button>
                  )}
                </div>
              </div>

              <div className="field-grid">
                {ITEM_FIELDS.map((field) => {
                  const flagged = row.reasons[field].length > 0;
                  const done = flagged && checked.has(key(row, field));
                  const id = `f-${row.line_no}-${field}`;
                  return (
                    <div key={field} className={`field ${flagged ? (done ? "done" : "flagged") : ""}`}>
                      <label htmlFor={id}>{FIELD_LABEL[field]}</label>
                      <div className="row" style={{ gap: "0.35rem", flexWrap: "nowrap" }}>
                        <input id={id} type="text" value={row.values[field]} readOnly={signed} onChange={(e) => edit(row, field, e.target.value)} />
                        {flagged && !done && (
                          <button type="button" className="tiny" onClick={() => mark([key(row, field)])} aria-label={`${FIELD_LABEL[field]} on line ${row.line_no} is correct`}>Correct</button>
                        )}
                      </div>
                      {row.raw[field] && <div className="raw">As written: <span className="mono">{row.raw[field]}</span></div>}
                      {flagged && (
                        <div className="reasons">
                          {done ? "Confirmed" : "Check"}: {row.reasons[field].map((r) => REASON_TEXT[r] ?? r).join("; ")}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>

              {reconciled && reconciled.match !== "exact" && reconciled.candidates.length > 0 && (
                <div className="candidates">
                  <span className="muted">Closest catalogue entries:</span>
                  {reconciled.candidates.slice(0, 4).map((c) => (
                    <button type="button" className="tiny" key={c.catalogue_id} onClick={() => edit(row, "drug_name", c.label.split(" (")[0])}>{c.label}</button>
                  ))}
                </div>
              )}
            </div>
          );
        })}
        {!signed && (
          <button type="button" className="ghost" style={{ marginTop: "0.5rem" }}
            onClick={() => setRows((current) => [...current, blankRow(Math.max(0, ...current.map((r) => r.line_no)) + 1)])}>
            + Add a line the reader missed
          </button>
        )}
      </div>

      {asks.size > 0 && (
        <div className="card stack">
          <div>
            <h3>{patient?.access === "granted" ? <>Information missing from {patient.name ?? "the patient"}&apos;s record</> : "Ask the patient"}</h3>
            {patient?.access !== "granted" && <p className="muted small">No patient record is being used, so what the patient tells you here is used for this review only.</p>}
            <p className="muted small">Ask the patient. If you cannot, leave it as “not known”: the pharmacist will be told it could not be checked.</p>
          </div>
          {asks.has("allergies") && (
            <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
              <legend style={{ fontWeight: 600, fontSize: "0.9rem" }}>Drug allergies</legend>
              <div className="row" style={{ margin: "0.3rem 0" }}>
                <label style={{ fontWeight: 400 }}><input type="radio" name="allergy" checked={allergyChoice === "unknown"} onChange={() => setAllergyChoice("unknown")} /> Not known</label>
                <label style={{ fontWeight: 400 }}><input type="radio" name="allergy" checked={allergyChoice === "none"} onChange={() => setAllergyChoice("none")} /> Patient reports none</label>
                <label style={{ fontWeight: 400 }}><input type="radio" name="allergy" checked={allergyChoice === "list"} onChange={() => setAllergyChoice("list")} /> Patient reports these</label>
              </div>
              {allergyChoice === "list" && (
                <textarea aria-label="Allergies, one per line" placeholder={"One per line, for example:\nPenicillin"} value={allergyText} onChange={(e) => setAllergyText(e.target.value)} />
              )}
            </fieldset>
          )}
          {asks.has("active_medications") && (
            <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
              <legend style={{ fontWeight: 600, fontSize: "0.9rem" }}>Current medicines</legend>
              <div className="row" style={{ margin: "0.3rem 0" }}>
                <label style={{ fontWeight: 400 }}><input type="radio" name="meds" checked={medChoice === "unknown"} onChange={() => setMedChoice("unknown")} /> Not known</label>
                <label style={{ fontWeight: 400 }}><input type="radio" name="meds" checked={medChoice === "none"} onChange={() => setMedChoice("none")} /> Patient takes none</label>
                <label style={{ fontWeight: 400 }}><input type="radio" name="meds" checked={medChoice === "list"} onChange={() => setMedChoice("list")} /> Patient takes these</label>
              </div>
              {medChoice === "list" && (
                <textarea aria-label="Current medicines, one per line" placeholder={"One per line: name, strength, dose, frequency\nWarfarin, 5 mg, 1, OD"} value={medText} onChange={(e) => setMedText(e.target.value)} />
              )}
            </fieldset>
          )}
        </div>
      )}

      <div>
        <label htmlFor="note">Note for the pharmacist (optional)</label>
        <input id="note" type="text" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
      </div>

      <div className="row">
        <button className="primary" type="submit" disabled={busy || outstanding.length > 0 || missingName}>
          {busy ? "Sending…" : "Confirm and run safety checks"}
        </button>
        {outstanding.length > 0 && <span className="muted small">{outstanding.length} highlighted field{outstanding.length === 1 ? "" : "s"} still to check.</span>}
        {outstanding.length === 0 && missingName && <span className="muted small">Every line needs a medicine name.</span>}
      </div>
    </form>
  );
}
