"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Shell, { useSession } from "@/components/Shell";
import { ApiError, api, formatClock, formatTime, postForm, postJson } from "@/lib/api";
import type { ConsentRequest } from "@/lib/types";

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

const SCOPE_LABEL: Record<string, string> = {
  allergies: "allergies", active_medications: "current medicines", vitals: "weight, height and blood type",
  history: "medical history", past_prescriptions: "past prescriptions",
};
const ENDED: Record<string, string> = {
  denied: "The patient declined.",
  expired: "The request expired before it was approved.",
  locked: "Too many wrong codes were entered.",
  cancelled: "The request was cancelled.",
};

type PatientChoice = { mode: "consent"; request: ConsentRequest } | { mode: "without"; label: string };

/** Find the patient by NIC and ask for consent; or carry on without their record. */
function PatientStep({ onChoice, choice }: { onChoice: (c: PatientChoice | null) => void; choice: PatientChoice | null }) {
  const { meta } = useSession();
  const [nic, setNic] = useState("");
  const [request, setRequest] = useState<ConsentRequest | null>(null);
  const [code, setCode] = useState("");
  const [label, setLabel] = useState("");
  const [withoutOpen, setWithoutOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState<{ patient_id: string; name: string; nic: string }[]>([]);

  useEffect(() => {
    if (meta?.demo_organisation) api<typeof demo>("/consent/demo/patients").then(setDemo).catch(() => undefined);
  }, [meta?.demo_organisation]);

  // While a request is pending, watch for the patient approving it in the app.
  useEffect(() => {
    if (!request || request.status !== "pending") return;
    const timer = setInterval(() => {
      api<ConsentRequest>(`/consent/${request.request_id}`).then((latest) => {
        setRequest(latest);
        if (latest.status === "approved") onChoice({ mode: "consent", request: latest });
      }).catch(() => undefined);
    }, 2500);
    return () => clearInterval(timer);
  }, [request, onChoice]);

  async function ask(event?: React.FormEvent, value?: string) {
    event?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await postJson<ConsentRequest>("/consent", { nic: value ?? nic, purpose: "dispense" });
      setRequest(created);
      setCode("");
      if (created.status === "approved") onChoice({ mode: "consent", request: created });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
    setBusy(false);
  }

  async function submitCode(event: React.FormEvent) {
    event.preventDefault();
    if (!request) return;
    setBusy(true);
    setError(null);
    try {
      const approved = await postJson<ConsentRequest>(`/consent/${request.request_id}/otp`, { code });
      setRequest(approved);
      onChoice({ mode: "consent", request: approved });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
      api<ConsentRequest>(`/consent/${request.request_id}`).then(setRequest).catch(() => undefined);
    }
    setBusy(false);
  }

  function reset() {
    if (request?.status === "pending") postJson(`/consent/${request.request_id}/cancel`, {}).catch(() => undefined);
    setRequest(null);
    setNic("");
    setCode("");
    setError(null);
    onChoice(null);
  }

  if (choice?.mode === "consent" && choice.request.patient) {
    const grant = choice.request.grant;
    return (
      <div className="card stack">
        <div className="spread">
          <div>
            <label style={{ marginBottom: 0 }}>Patient</label>
            <h2 style={{ margin: "0.2rem 0" }}>{choice.request.patient.name}</h2>
            <p className="muted small" style={{ margin: 0 }}>
              Consent in force for {(grant?.scope ?? choice.request.scope).map((s) => SCOPE_LABEL[s] ?? s).join(", ")}
              {grant && <> until {formatTime(grant.expires_at)}</>}
              {choice.request.decided_via === "existing_grant" ? " (standing consent)" : choice.request.decided_via === "otp" ? " (code given at the counter)" : " (approved in the app)"}.
            </p>
          </div>
          <button type="button" className="ghost" onClick={reset}>Change patient</button>
        </div>
      </div>
    );
  }
  if (choice?.mode === "without") {
    return (
      <div className="card stack">
        <div className="spread">
          <div>
            <label style={{ marginBottom: 0 }}>Patient</label>
            <h2 style={{ margin: "0.2rem 0" }}>{choice.label || "Not identified"}</h2>
            <p className="muted small" style={{ margin: 0 }}>
              No patient record will be read. You will be asked about allergies and current medicines; anything not known goes to the pharmacist as “requires review”.
            </p>
          </div>
          <button type="button" className="ghost" onClick={reset}>Change</button>
        </div>
      </div>
    );
  }

  return (
    <div className="card stack">
      <div>
        <h2 style={{ marginBottom: "0.2rem" }}>Patient</h2>
        <p className="muted small" style={{ margin: 0 }}>
          Enter the patient&apos;s NIC number to ask for their consent. They approve in the PharmaLens app, or read you the code sent to their email.
        </p>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}

      {!request && (
        <form className="row" onSubmit={ask}>
          <div className="grow" style={{ maxWidth: 320 }}>
            <label htmlFor="nic">NIC number</label>
            <input id="nic" type="text" autoComplete="off" placeholder="200012345678 or 001234567V" value={nic}
              onChange={(e) => setNic(e.target.value.toUpperCase())} required />
          </div>
          <button type="submit" className="primary" disabled={busy || nic.trim().length < 10} style={{ alignSelf: "flex-end" }}>
            {busy ? "Asking…" : "Ask for access"}
          </button>
        </form>
      )}

      {request && request.status === "pending" && (
        <div className="consent-steps">
          <div className="notice info row" role="status">
            <span className="spinner" aria-hidden style={{ flex: "none" }} />
            <span style={{ flex: "1 1 0", minWidth: 0 }}>Waiting for the patient. {request.message ?? "If this person is registered with PharmaLens, they have been asked to approve."}</span>
          </div>
          <form className="row" onSubmit={submitCode}>
            <div>
              <label htmlFor="consent-code">Code the patient reads to you</label>
              <input id="consent-code" className="code-input" type="text" inputMode="numeric" maxLength={6} autoComplete="off"
                value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
            </div>
            <button type="submit" className="primary" disabled={busy || code.length !== 6} style={{ alignSelf: "flex-end" }}>Check code</button>
            <span className="muted small" style={{ alignSelf: "flex-end" }}>
              {request.code_attempts_left ?? 5} attempt{request.code_attempts_left === 1 ? "" : "s"} left · expires {formatClock(request.expires_at)}
            </span>
          </form>
          <div><button type="button" className="ghost" onClick={reset}>Cancel and start again</button></div>
        </div>
      )}

      {request && ENDED[request.status] && (
        <div className="notice warn" role="status">
          {ENDED[request.status]} <button type="button" className="ghost" onClick={reset}>Try again</button>
        </div>
      )}

      <details open={withoutOpen} onToggle={(e) => setWithoutOpen((e.target as HTMLDetailsElement).open)}>
        <summary>Continue without the patient&apos;s record</summary>
        <p className="muted small">
          For a patient who is not registered, has no phone with them, or does not consent. The review still runs on what they tell you.
        </p>
        <div className="row">
          <div className="grow" style={{ maxWidth: 320 }}>
            <label htmlFor="label">How you will recognise them in the queue (optional)</label>
            <input id="label" type="text" maxLength={120} placeholder="e.g. first name, or ticket number" value={label} onChange={(e) => setLabel(e.target.value)} />
          </div>
          <button type="button" style={{ alignSelf: "flex-end" }} onClick={() => {
            if (request?.status === "pending") postJson(`/consent/${request.request_id}/cancel`, {}).catch(() => undefined);
            onChoice({ mode: "without", label: label.trim() });
          }}>Continue without record</button>
        </div>
      </details>

      {demo.length > 0 && !request && (
        <details>
          <summary className="small">Demo: synthetic patients and their made-up NICs</summary>
          <table>
            <tbody>
              {demo.map((p) => (
                <tr key={p.patient_id}>
                  <td>{p.name}<div className="muted small mono">{p.patient_id}</div></td>
                  <td className="mono">{p.nic}</td>
                  <td><button type="button" className="tiny" onClick={() => { setNic(p.nic); ask(undefined, p.nic); }}>Use</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </div>
  );
}

function NewPrescription() {
  const router = useRouter();
  const { meta } = useSession();
  const [choice, setChoice] = useState<PatientChoice | null>(null);
  const [mode, setMode] = useState<"image" | "typed">("image");
  const [file, setFile] = useState<File | null>(null);
  const [lines, setLines] = useState<TypedLine[]>([{ ...EMPTY }]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [samples, setSamples] = useState<{ name: string; description: string }[]>([]);
  const [sampleName, setSampleName] = useState("");

  useEffect(() => {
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

  const filledLines = lines.filter((l) => l.drug_name.trim());
  const patientReady = choice !== null && (choice.mode === "without" || choice.request.status === "approved");
  const entryReady = mode === "image" ? Boolean(file) : filledLines.length > 0;
  const ready = patientReady && entryReady;

  function updateLine(index: number, key: keyof TypedLine, value: string) {
    setLines((current) => current.map((line, i) => (i === index ? { ...line, [key]: value } : line)));
  }

  async function submit() {
    setBusy(true);
    setError(null);
    const form = new FormData();
    if (choice?.mode === "consent") form.set("consent_request_id", choice.request.request_id);
    else if (choice?.mode === "without" && choice.label) form.set("patient_label", choice.label);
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
    <div className="stack">
      <div>
        <h1>New prescription</h1>
        <p className="muted">Identify the patient, then upload a photo of the prescription or type it in.</p>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}

      <PatientStep choice={choice} onChoice={setChoice} />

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
        <button className="primary" type="button" onClick={submit} disabled={!ready || busy}>{busy ? "Starting…" : "Start safety review"}</button>
        <span className="muted small">
          {!patientReady ? "First identify the patient, or choose to continue without their record." : !entryReady ? (mode === "image" ? "Add the prescription image." : "Type at least one medicine.") : "The review pauses for your confirmation before any rule is applied to uncertain text."}
        </span>
      </div>
    </div>
  );
}

export default function Page() {
  return <Shell><NewPrescription /></Shell>;
}
