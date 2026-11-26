"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError, postJson } from "@/lib/api";
import type { User } from "@/lib/types";

type LoginReply = User | { mfa_required: true; challenge_id: string };

function home(user: User): string {
  if (user.kind === "admin") return "/admin";
  if (user.kind === "patient") return "/me";
  return user.organisation?.status === "verified" ? "/" : "/team";
}

export default function LoginPage() {
  const router = useRouter();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
      setBusy(false);
    }
  }

  function signIn(event: React.FormEvent) {
    event.preventDefault();
    run(async () => {
      const reply = await postJson<LoginReply>("/auth/login", { identifier, password });
      if ("mfa_required" in reply) {
        setChallenge(reply.challenge_id);
        setBusy(false);
        return;
      }
      router.replace(home(reply));
    });
  }

  function confirmCode(event: React.FormEvent) {
    event.preventDefault();
    run(async () => {
      const user = await postJson<User>("/auth/mfa", { challenge_id: challenge, code });
      router.replace(home(user));
    });
  }

  return (
    <div className="login-wrap">
      {challenge ? (
        <form className="card login-card stack" onSubmit={confirmCode}>
          <div>
            <h1>Enter your sign-in code</h1>
            <p className="muted">Administrator accounts need a second step. We sent a 6-digit code to your email address.</p>
          </div>
          {error && <div className="notice error" role="alert">{error}</div>}
          <div>
            <label htmlFor="code">Code</label>
            <input id="code" type="text" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
              value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus />
          </div>
          <button className="primary" type="submit" disabled={busy || code.length !== 6}>{busy ? "Checking…" : "Sign in"}</button>
          <button type="button" className="ghost" onClick={() => { setChallenge(null); setCode(""); setPassword(""); }}>Start again</button>
        </form>
      ) : (
        <form className="card login-card stack" onSubmit={signIn}>
          <div>
            <h1>PharmaLens</h1>
            <p className="muted">Prescription safety review for pharmacies and clinics. Prototype with synthetic data only.</p>
          </div>
          {error && <div className="notice error" role="alert">{error}</div>}
          <div>
            <label htmlFor="identifier">Email</label>
            <input id="identifier" type="text" autoComplete="username" value={identifier}
              onChange={(e) => setIdentifier(e.target.value)} required autoFocus />
          </div>
          <div>
            <label htmlFor="password">Password</label>
            <input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </div>
          <button className="primary" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
          <p className="small" style={{ margin: 0 }}>
            <Link href="/register">Register a pharmacy or clinic</Link> · <Link href="/invite">Set up an invited account</Link>
          </p>
          <p className="muted small">
            Demo accounts (synthetic) sign in with a short name instead of an email: <span className="mono">staff</span>,{" "}
            <span className="mono">pharmacist</span>, <span className="mono">doctor</span>, <span className="mono">admin</span> and{" "}
            <span className="mono">patient</span>. Passwords are set in the deployment&apos;s environment. Codes sent by email appear in the API log during development.
          </p>
        </form>
      )}
    </div>
  );
}
