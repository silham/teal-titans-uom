"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ApiError, postJson } from "@/lib/api";
import { IconCheck } from "@/components/icons";
import type { User } from "@/lib/types";

type LoginReply = User | { mfa_required: true; challenge_id: string };

function home(user: User): string {
  if (user.kind === "admin") return "/admin";
  if (user.kind === "patient") return "/me";
  if (user.organisation?.status !== "verified") return "/team";
  return user.organisation.kind === "clinic" ? "/records" : "/queue";
}

const COPY = {
  patient: {
    title: "Patient sign-in",
    blurb: "See your health record, control who can access it, and show prescription codes at the pharmacy.",
    brandTitle: "Your record, your rules.",
    points: ["Decide who can see your record", "Stop access at any time", "Carry prescriptions as one-time codes"],
  },
  hcp: {
    title: "Healthcare professional sign-in",
    blurb: "For pharmacies and clinics. Review prescriptions, screen for risks, and make dispensing decisions.",
    brandTitle: "Catch risks before dispensing.",
    points: ["Evidence-linked safety alerts", "Deterministic clinical rules", "A full, auditable review trail"],
  },
  default: {
    title: "Sign in",
    blurb: "Prescription safety review for pharmacies and clinics. Prototype with synthetic data only.",
    brandTitle: "Prescription safety, before dispensing.",
    points: ["Pharmacist-in-the-loop by design", "Evidence-linked alerts", "Synthetic data only"],
  },
};

function Brand() {
  return (
    <Link href="/" className="brand">
      <span className="brand-mark" aria-hidden>
        <svg width="17" height="17" viewBox="0 0 16 16"><circle cx="7" cy="7" r="4.2" fill="none" stroke="#fff" strokeWidth="1.8" /><path d="M10.2 10.2 14 14" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" /></svg>
      </span>
      PharmaLens
    </Link>
  );
}

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const audience = params.get("audience");
  const copy = audience === "patient" ? COPY.patient : audience === "hcp" ? COPY.hcp : COPY.default;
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
      if ("mfa_required" in reply) { setChallenge(reply.challenge_id); setBusy(false); return; }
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
    <div className="auth">
      <aside className="auth-brand">
        <span className="glow" style={{ width: 280, height: 280, background: "#bdf3ee", top: -60, right: -40 }} aria-hidden />
        <span className="glow" style={{ width: 220, height: 220, background: "#0b5a54", bottom: -40, left: -30 }} aria-hidden />
        <Brand />
        <div className="auth-brand-body">
          <p className="eyebrow">{audience === "patient" ? "For patients" : audience === "hcp" ? "For pharmacies & clinics" : "PharmaLens"}</p>
          <h2>{copy.brandTitle}</h2>
          <p>A pharmacist-in-the-loop intelligence layer that identifies medication risks before dispensing.</p>
          <ul className="auth-points">
            {copy.points.map((p) => (
              <li key={p}><span className="tick"><IconCheck size={15} /></span>{p}</li>
            ))}
          </ul>
        </div>
        <p className="small" style={{ color: "rgba(255,255,255,0.7)", margin: 0 }}>Prototype with synthetic data only. Not for clinical use.</p>
      </aside>

      <div className="auth-form-wrap">
        {challenge ? (
          <form className="card auth-card stack" onSubmit={confirmCode}>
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
          <form className="card auth-card stack" onSubmit={signIn}>
            <div>
              <div className="hide-lg" style={{ marginBottom: "0.75rem" }}><Brand /></div>
              <h1>{copy.title}</h1>
              <p className="muted">{copy.blurb}</p>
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
            {audience !== "patient" && (
              <p className="small" style={{ margin: 0 }}>
                <Link href="/register">Register a pharmacy or clinic</Link> · <Link href="/invite">Set up an invited account</Link>
              </p>
            )}
            <p className="muted small">
              Demo accounts (synthetic) sign in with a short name instead of an email: <span className="mono">staff</span>,{" "}
              <span className="mono">pharmacist</span>, <span className="mono">doctor</span>, <span className="mono">admin</span> and{" "}
              <span className="mono">patient</span>. Passwords are set in the deployment&apos;s environment. Codes sent by email appear in the API log during development.
            </p>
          </form>
        )}
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="login-wrap"><p className="muted row"><span className="spinner" aria-hidden /> Loading…</p></div>}>
      <LoginForm />
    </Suspense>
  );
}
