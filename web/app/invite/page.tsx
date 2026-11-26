"use client";

import Link from "next/link";
import { useState } from "react";
import { ApiError, postJson } from "@/lib/api";

export default function InvitePage() {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await postJson("/auth/accept-invite", { email, code, password });
      setDone(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
    setBusy(false);
  }

  return (
    <div className="login-wrap">
      {done ? (
        <div className="card login-card stack">
          <h1>Account ready</h1>
          <p>Your password is set. Sign in with your email address.</p>
          <Link className="button primary" href="/login">Sign in</Link>
        </div>
      ) : (
        <form className="card login-card stack" onSubmit={submit}>
          <div>
            <h1>Set up your account</h1>
            <p className="muted">Use the code from your invitation email. It is valid for 3 days.</p>
          </div>
          {error && <div className="notice error" role="alert">{error}</div>}
          <div><label htmlFor="email">Email</label><input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" /></div>
          <div>
            <label htmlFor="code">Invitation code</label>
            <input id="code" className="code-input" type="text" inputMode="numeric" maxLength={6} value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required />
          </div>
          <div><label htmlFor="password">New password (at least 10 characters)</label><input id="password" type="password" minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="new-password" /></div>
          <button className="primary" type="submit" disabled={busy || code.length !== 6}>{busy ? "Saving…" : "Set password"}</button>
          <p className="small" style={{ margin: 0 }}><Link href="/login">← Sign in</Link></p>
        </form>
      )}
    </div>
  );
}
