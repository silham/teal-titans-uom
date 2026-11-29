"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import ConsentLookup from "@/components/ConsentLookup";
import PhoneCapture, { QualityNote } from "@/components/PhoneCapture";
import Shell, { useSession } from "@/components/Shell";
import { ApiError, api, formatTime, postForm, postJson } from "@/lib/api";
import { erxLineText } from "@/lib/labels";
import type { ConsentRequest, PharmacyErx, Scan } from "@/lib/types";
import PageHead from "@/components/PageHead";
import { IconNewRx } from "@/components/icons";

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

type PatientChoice = { mode: "consent"; request: ConsentRequest } | { mode: "without"; label: string };

/** Find the patient by NIC and ask for consent; or carry on without their record. */
function PatientStep({ onChoice, choice, initial }: {
  onChoice: (c: PatientChoice | null) => void; choice: PatientChoice | null; initial: ConsentRequest | null;
}) {
  const [label, setLabel] = useState("");
  const [withoutOpen, setWithoutOpen] = useState(false);
  const [viaPhone, setViaPhone] = useState(false);
  const [started, setStarted] = useState<ConsentRequest | null>(initial);
  const approved = useCallback((request: ConsentRequest) => onChoice({ mode: "consent", request }), [onChoice]);
  useEffect(() => { if (initial) setStarted(initial); }, [initial]);

  // The phone scanned the patient's code: that started a consent request; continue with it here.
  const scanned = useCallback(async (scan: Scan) => {
    setViaPhone(false);
    if (scan.consent_request_id) setStarted(await api<ConsentRequest>(`/consent/${scan.consent_request_id}`));
  }, []);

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
          <button type="button" className="ghost" onClick={() => onChoice(null)}>Change patient</button>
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
              No patient record will be read. You will be asked about allergies and current medicines; anything not known, such as the patient&apos;s conditions, goes to the pharmacist as “requires review”.
            </p>
          </div>
          <button type="button" className="ghost" onClick={() => onChoice(null)}>Change</button>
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
      {viaPhone ? (
        <PhoneCapture purpose="patient_code" onScan={scanned} onCancel={() => setViaPhone(false)} />
      ) : (
        <>
          <ConsentLookup key={started?.request_id ?? "nic"} purpose="dispense" onApproved={approved} initial={started} />
          {!started && (
            <div><button type="button" className="ghost" onClick={() => setViaPhone(true)}>Or scan the code in the patient&apos;s app with your phone</button></div>
          )}
        </>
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
          {/* Choosing this unmounts the lookup, which cancels a request still pending. */}
          <button type="button" style={{ alignSelf: "flex-end" }} onClick={() => onChoice({ mode: "without", label: label.trim() })}>Continue without record</button>
        </div>
      </details>
    </div>
  );
}

interface Redeemed { e_prescription: PharmacyErx; consent_request: ConsentRequest | null }

/** An e-prescription from the patient's app: the code typed in, or scanned with the paired phone. Redeeming it
 *  asks the patient for consent to see their record; it does not open the record by itself. */
function ErxEntry({ erx, onRedeemed, onClear }: {
  erx: PharmacyErx | null; onRedeemed: (erx: PharmacyErx, consent: ConsentRequest | null) => void; onClear: () => void;
}) {
  const [code, setCode] = useState("");
  const [viaPhone, setViaPhone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function redeem(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const redeemed = await postJson<Redeemed>("/erx/redeem", { code });
      onRedeemed(redeemed.e_prescription, redeemed.consent_request);
      setCode("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
    setBusy(false);
  }

  const scanned = useCallback(async (scan: Scan) => {
    setViaPhone(false);
    if (!scan.e_prescription_id) return;
    try {
      const found = await api<{ e_prescription: PharmacyErx; consent_request_id: string | null }>(`/erx/redeemed/${scan.e_prescription_id}`);
      const consent = scan.consent_request_id ? await api<ConsentRequest>(`/consent/${scan.consent_request_id}`) : null;
      postJson(`/scanning/scans/${scan.scan_id}/use`, {}).catch(() => undefined);
      onRedeemed(found.e_prescription, consent);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }, [onRedeemed]);

  if (erx) {
    return (
      <div className="stack">
        <div className="spread">
          <div>
            <strong>E-prescription for {erx.patient_name}</strong>
            <div className="muted small">
              {erx.doctor_name} (registration {erx.licence_number}), {erx.clinic_name} · written {formatTime(erx.issued_at)} · can be filled until {formatTime(erx.expires_at)}
            </div>
          </div>
          <button type="button" className="ghost" onClick={onClear}>Use a different e-prescription</button>
        </div>
        <ul className="erx-lines">{erx.items.map((line) => <li key={line.line_no}>{erxLineText(line)}</li>)}</ul>
        {erx.note && <p className="small" style={{ margin: 0 }}><strong>Doctor&apos;s note:</strong> {erx.note}</p>}
        <p className="muted small" style={{ margin: 0 }}>
          Signed by the doctor: the lines cannot be changed here. If one is wrong, escalate it to the prescriber after the review. It is filled when a pharmacist approves it, and only once.
        </p>
      </div>
    );
  }
  return (
    <div className="stack">
      {error && <div className="notice error" role="alert">{error}</div>}
      {viaPhone ? (
        <PhoneCapture purpose="e_prescription" onScan={scanned} onCancel={() => setViaPhone(false)} />
      ) : (
        <>
          <form className="row" onSubmit={redeem}>
            <div>
              <label htmlFor="erx-code">Code shown in the patient&apos;s app</label>
              <input id="erx-code" className="erx-code-input" type="text" autoComplete="off" placeholder="ABCDE-FGHJK" maxLength={40}
                value={code} onChange={(e) => setCode(e.target.value)} />
            </div>
            <button type="submit" style={{ alignSelf: "flex-end" }} disabled={busy || code.trim().length < 6}>{busy ? "Opening…" : "Open e-prescription"}</button>
          </form>
          <div><button type="button" className="ghost" onClick={() => setViaPhone(true)}>Or scan it with your phone</button></div>
          <p className="muted small" style={{ margin: 0 }}>The code works once and only for a few minutes. Opening it asks the patient to let you see their allergies, medicines and conditions, as a NIC would.</p>
        </>
      )}
    </div>
  );
}

function NewPrescription() {
  const router = useRouter();
  const { meta } = useSession();
  const [choice, setChoice] = useState<PatientChoice | null>(null);
  const [mode, setMode] = useState<"image" | "typed" | "erx">("image");
  const [erx, setErx] = useState<PharmacyErx | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [lines, setLines] = useState<TypedLine[]>([{ ...EMPTY }]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [samples, setSamples] = useState<{ name: string; description: string }[]>([]);
  const [sampleName, setSampleName] = useState("");
  const [scan, setScan] = useState<Scan | null>(null);
  const [photoByPhone, setPhotoByPhone] = useState(false);
  const [startedRequest, setStartedRequest] = useState<ConsentRequest | null>(null);

  // Opened from the incoming scans tray: ?scan=… (a photo), ?consent_request=…&scan=… (a patient code) or
  // ?erx=…&consent_request=…&scan=… (an e-prescription).
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const scanId = params.get("scan");
    const requestId = params.get("consent_request");
    const erxId = params.get("erx");
    if (erxId) {
      setMode("erx");
      api<{ e_prescription: PharmacyErx }>(`/erx/redeemed/${erxId}`).then((found) => setErx(found.e_prescription))
        .catch((err) => setError(err instanceof ApiError ? err.message : "That e-prescription is no longer available."));
      if (scanId && !requestId) postJson(`/scanning/scans/${scanId}/use`, {}).catch(() => undefined);
    }
    if (requestId) {
      api<ConsentRequest>(`/consent/${requestId}`).then(setStartedRequest).catch(() => undefined);
      if (scanId) postJson(`/scanning/scans/${scanId}/use`, {}).catch(() => undefined);
    } else if (scanId) {
      api<Scan[]>("/scanning/scans").then((tray) => {
        const found = tray.find((t) => t.scan_id === scanId && t.kind === "prescription_image");
        if (found) { setScan(found); setMode("image"); } else setError("That scan is no longer available.");
      }).catch(() => undefined);
    }
  }, []);

  // While this page holds a photo from the phone, it keeps checking in; if the page is closed without
  // using it, the photo goes back to the tray.
  useEffect(() => {
    if (!scan?.session_id) return;
    const timer = setInterval(() => api(`/scanning/sessions/${scan.session_id}`).catch(() => undefined), 5000);
    return () => clearInterval(timer);
  }, [scan?.session_id]);

  // An e-prescription names its patient: start their consent request (or take the consent already in force).
  const erxRedeemed = useCallback((redeemed: PharmacyErx, consent: ConsentRequest | null) => {
    setErx(redeemed);
    setChoice(null);
    setStartedRequest(consent);
  }, []);

  const photoArrived = useCallback((arrived: Scan) => {
    setPhotoByPhone(false);
    setScan(arrived);
    setFile(null);
    setSampleName("");
  }, []);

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
  const entryReady = mode === "image" ? Boolean(file || scan) : mode === "erx" ? Boolean(erx) : filledLines.length > 0;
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
    if (mode === "erx" && erx) form.set("e_prescription_id", erx.e_prescription_id);
    else if (mode === "image" && scan) form.set("scan_id", scan.scan_id);
    else if (mode === "image" && file) form.set("image", file);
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
      <PageHead icon={<IconNewRx size={26} />} title="New prescription"
        subtitle="Identify the patient, then upload a photo of the prescription, type it in, or open the e-prescription the patient shows you." />
      {error && <div className="notice error" role="alert">{error}</div>}

      <PatientStep choice={choice} onChoice={setChoice} initial={startedRequest} />

      <div className="card stack">
        <div className="tabs" role="tablist" aria-label="How to enter the prescription" style={{ marginBottom: 0 }}>
          <button type="button" role="tab" aria-selected={mode === "image"} className={mode === "image" ? "active" : ""} onClick={() => setMode("image")}>Upload image</button>
          <button type="button" role="tab" aria-selected={mode === "typed"} className={mode === "typed" ? "active" : ""} onClick={() => setMode("typed")}>Type it in</button>
          <button type="button" role="tab" aria-selected={mode === "erx"} className={mode === "erx" ? "active" : ""} onClick={() => setMode("erx")}>E-prescription</button>
        </div>

        {mode === "erx" ? (
          <ErxEntry erx={erx} onRedeemed={erxRedeemed} onClear={() => { setErx(null); setStartedRequest(null); setChoice(null); }} />
        ) : mode === "image" && (photoByPhone || scan) ? (
          <div className="stack">
            {photoByPhone && <PhoneCapture purpose="prescription_image" onScan={photoArrived} onCancel={() => setPhotoByPhone(false)} />}
            {scan && (
              <>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img className="scan-preview" src={`/api/scanning/scans/${scan.scan_id}/image`} alt="Prescription photo from your phone" />
                <p className="muted small" style={{ margin: 0 }}>Photo from {scan.member_name ?? "your phone"}, {formatTime(scan.created_at)}.</p>
                <QualityNote scan={scan} />
                <div><button type="button" className="ghost" onClick={() => {
                  postJson(`/scanning/scans/${scan.scan_id}/discard`, {}).catch(() => undefined);
                  setScan(null);
                }}>Use a different photo</button></div>
              </>
            )}
            {meta && meta.extractor !== "mock" && (
              <div className="notice info">
                The photo is sent to an external AI service ({meta?.extractor}) to be read.
              </div>
            )}
          </div>
        ) : mode === "image" ? (
          <div className="stack">
            <div><button type="button" onClick={() => setPhotoByPhone(true)}>Take the photo with your phone</button></div>
            <div>
              <label htmlFor="image">Or upload a prescription image (PNG, JPEG or WebP, up to 12 MB)</label>
              <input id="image" type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => { setSampleName(""); setFile(e.target.files?.[0] ?? null); }} />
            </div>
            {samples.length > 0 && (meta?.demo_organisation || meta?.extractor === "mock") && (
              <div>
                <label htmlFor="sample">Or use a sample prescription</label>
                <select id="sample" value={sampleName} onChange={(e) => useSample(e.target.value)}>
                  <option value="">Choose a sample…</option>
                  {samples.map((s) => <option key={s.name} value={s.name}>{s.name}: {s.description}</option>)}
                </select>
                {sampleName && file && <p className="muted small" style={{ margin: "0.3rem 0 0" }}>Sample {sampleName} selected.</p>}
              </div>
            )}
            {meta?.extractor === "mock" ? (
              <div className="notice info">
                Offline demo reader: it recognises only the sample prescriptions listed above. For any other image you will be asked to type the lines in. No image leaves this server.
              </div>
            ) : meta && (
              <div className="notice info">
                The image is sent to an external AI service ({meta?.extractor}) to be read.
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
          {!patientReady ? "First identify the patient, or choose to continue without their record." : !entryReady ? (mode === "image" ? "Add the prescription image." : mode === "erx" ? "Open the e-prescription with the code from the patient's app." : "Type at least one medicine.") : "The review pauses for your confirmation before any rule is applied to uncertain text."}
        </span>
      </div>
    </div>
  );
}

export default function Page() {
  return <Shell><NewPrescription /></Shell>;
}
