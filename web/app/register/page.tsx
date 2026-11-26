"use client";

import Link from "next/link";
import { useState } from "react";
import { ApiError, postForm, postJson } from "@/lib/api";

type Kind = "pharmacy" | "clinic";

export default function RegisterPage() {
  const [kind, setKind] = useState<Kind>("pharmacy");
  const [professional, setProfessional] = useState<"pharmacist" | "doctor" | "none">("pharmacist");
  const [email, setEmail] = useState("");
  const [stage, setStage] = useState<"form" | "verify" | "done">("form");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    form.set("organisation_kind", kind);
    form.set("professional_kind", professional);
    const file = form.get("licence_document");
    if (file instanceof File && file.size === 0) form.delete("licence_document");
    try {
      await postForm("/organisations/register", form);
      setEmail(String(form.get("email")));
      setStage("verify");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
    setBusy(false);
  }

  async function verify(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await postJson("/auth/verify-email", { email, code });
      setStage("done");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
    setBusy(false);
  }

  return (
    <main style={{ maxWidth: 760 }}>
      <div className="stack">
        <div>
          <p className="small" style={{ margin: 0 }}><Link href="/login">← Sign in</Link></p>
          <h1>Register a pharmacy or clinic</h1>
          <p className="muted">
            A PharmaLens administrator checks the licence before your organisation can ask patients for access to their records.
            Patients use the PharmaLens app instead.
          </p>
        </div>
        {error && <div className="notice error" role="alert">{error}</div>}

        {stage === "form" && (
          <form className="card stack" onSubmit={submit}>
            <fieldset>
              <legend>Organisation</legend>
              <div className="row" role="radiogroup" aria-label="Kind of organisation">
                <label className="choice"><input type="radio" checked={kind === "pharmacy"} onChange={() => { setKind("pharmacy"); setProfessional("pharmacist"); }} /> Pharmacy</label>
                <label className="choice"><input type="radio" checked={kind === "clinic"} onChange={() => { setKind("clinic"); setProfessional("doctor"); }} /> Clinic or practice</label>
              </div>
              <div className="form-grid" style={{ marginTop: "0.6rem" }}>
                <div className="full"><label htmlFor="organisation_name">Name</label><input id="organisation_name" name="organisation_name" type="text" required minLength={2} /></div>
                <div><label htmlFor="licence_number">{kind === "pharmacy" ? "Pharmacy licence number" : "Registration number"}</label><input id="licence_number" name="licence_number" type="text" required /></div>
                <div><label htmlFor="phone">Phone</label><input id="phone" name="phone" type="text" /></div>
                <div className="full"><label htmlFor="address">Address</label><input id="address" name="address" type="text" /></div>
              </div>
            </fieldset>

            <fieldset>
              <legend>You (the owner)</legend>
              <div className="form-grid">
                <div><label htmlFor="owner_name">Full name</label><input id="owner_name" name="owner_name" type="text" required minLength={2} /></div>
                <div><label htmlFor="email">Email</label><input id="email" name="email" type="email" required autoComplete="email" /></div>
                <div className="full"><label htmlFor="password">Password (at least 10 characters)</label><input id="password" name="password" type="password" required minLength={10} autoComplete="new-password" /></div>
              </div>
              <div style={{ marginTop: "0.7rem" }}>
                <label>Your professional role</label>
                {kind === "pharmacy" && <label className="choice"><input type="radio" checked={professional === "pharmacist"} onChange={() => setProfessional("pharmacist")} /> I am a registered pharmacist</label>}
                {kind === "clinic" && <label className="choice"><input type="radio" checked={professional === "doctor"} onChange={() => setProfessional("doctor")} /> I am a registered doctor</label>}
                <label className="choice"><input type="radio" checked={professional === "none"} onChange={() => setProfessional("none")} /> I manage the organisation only</label>
              </div>
              {professional !== "none" && (
                <div className="form-grid" style={{ marginTop: "0.6rem" }}>
                  <div><label htmlFor="professional_number">{professional === "doctor" ? "SLMC registration number" : "Pharmacist registration number"}</label><input id="professional_number" name="professional_number" type="text" required /></div>
                  <div><label htmlFor="licence_document">Licence document (PDF, PNG or JPEG, up to 10 MB)</label><input id="licence_document" name="licence_document" type="file" accept="application/pdf,image/png,image/jpeg" /></div>
                </div>
              )}
            </fieldset>
            <div className="row">
              <button className="primary" type="submit" disabled={busy}>{busy ? "Registering…" : "Register"}</button>
              <span className="muted small">We will email you a code to confirm your address.</span>
            </div>
          </form>
        )}

        {stage === "verify" && (
          <form className="card stack" onSubmit={verify}>
            <h2>Check your email</h2>
            <p>We sent a 6-digit code to <strong>{email}</strong>. Enter it to confirm your address.</p>
            <div>
              <label htmlFor="code">Code</label>
              <input id="code" className="code-input" type="text" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
                value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus />
            </div>
            <div className="row">
              <button className="primary" type="submit" disabled={busy || code.length !== 6}>Confirm</button>
              <button type="button" className="ghost" onClick={() => postJson("/auth/resend-verification", { email }).catch(() => undefined)}>Send a new code</button>
            </div>
          </form>
        )}

        {stage === "done" && (
          <div className="card stack">
            <h2>Registration received</h2>
            <p>Your email is confirmed. A PharmaLens administrator will now check the licence details. You can sign in and add your team while you wait; you will get an email when the check is done.</p>
            <Link className="button primary" href="/login">Sign in</Link>
          </div>
        )}
      </div>
    </main>
  );
}
