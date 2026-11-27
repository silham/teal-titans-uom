"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";
import { api, postJson } from "@/lib/api";
import type { Meta, User } from "@/lib/types";

const SessionContext = createContext<{ user: User; meta: Meta | null } | null>(null);

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <Shell>");
  return value;
}

type Area = "work" | "admin" | "patient";

function linksFor(user: User): { href: string; label: string }[] {
  if (user.kind === "admin") {
    return [
      { href: "/admin", label: "Registrations" },
      { href: "/admin/monitoring", label: "Monitoring" },
      { href: "/admin/accounts", label: "Accounts" },
      { href: "/admin/audit", label: "Audit log" },
    ];
  }
  if (user.kind === "patient") return [{ href: "/me", label: "My record" }];
  const verified = user.organisation?.status === "verified";
  const pharmacy = user.organisation?.kind === "pharmacy";
  return [
    ...(verified && pharmacy ? [{ href: "/", label: "Queue" }, { href: "/new", label: "New prescription" }] : []),
    ...(verified ? [{ href: "/records", label: "Patients" }] : []),
    ...(verified && !pharmacy && user.roles.includes("doctor") ? [{ href: "/erx", label: "Prescriptions" }] : []),
    ...(verified && pharmacy && (user.roles.includes("staff") || user.roles.includes("pharmacist")) ? [{ href: "/phones", label: "Phones" }] : []),
    ...(user.roles.includes("owner") ? [{ href: "/team", label: "Team" }] : []),
    ...(verified && pharmacy && user.roles.includes("pharmacist") ? [{ href: "/audit", label: "Audit log" }] : []),
  ];
}

function homeFor(user: User): string {
  if (user.kind === "admin") return "/admin";
  if (user.kind === "patient") return "/me";
  if (user.organisation?.status !== "verified") return "/team";
  return user.organisation.kind === "clinic" ? "/records" : "/";
}

// Pages that only a pharmacy uses; a clinic is sent to its patients instead.
const PHARMACY_ONLY = new Set(["/", "/new", "/audit", "/phones"]);

const ORG_NOTICE: Record<string, string> = {
  pending: "Your organisation is waiting for a PharmaLens administrator to check its licence. You can add your team meanwhile; patient records stay closed until it is verified.",
  rejected: "Your organisation's registration was not approved. Contact PharmaLens support.",
  suspended: "Your organisation is suspended. Contact PharmaLens support.",
};

export default function Shell({ children, area = "work" }: { children: React.ReactNode; area?: Area }) {
  const [user, setUser] = useState<User | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    api<User>("/auth/me").then((me) => {
      // Each kind of account has its own part of the site.
      const expected: Area = me.kind === "admin" ? "admin" : me.kind === "patient" ? "patient" : "work";
      if (expected !== area) { router.replace(homeFor(me)); return; }
      if (me.organisation?.kind === "clinic" && (PHARMACY_ONLY.has(pathname) || pathname.startsWith("/rx/"))) {
        router.replace(homeFor(me));
        return;
      }
      // E-prescriptions are written in a clinic; a pharmacy fills them from the new-prescription page.
      if (me.organisation?.kind === "pharmacy" && pathname.startsWith("/erx")) {
        router.replace(homeFor(me));
        return;
      }
      setUser(me);
    }).catch(() => router.replace("/login"));
    api<Meta>("/meta").then(setMeta).catch(() => undefined);
  }, [router, area, pathname]);

  async function switchOrganisation(organisationId: string) {
    await postJson("/auth/organisation", { organisation_id: organisationId }).catch(() => undefined);
    window.location.href = "/";
  }

  async function signOut() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/login");
  }

  if (!user) {
    return (
      <main>
        <p className="muted row"><span className="spinner" aria-hidden /> Loading…</p>
      </main>
    );
  }

  const links = linksFor(user);
  const orgNotice = user.kind === "professional" && user.organisation ? ORG_NOTICE[user.organisation.status] : null;
  const unlicensed = user.kind === "professional" && !user.licence_verified
    && (user.roles.includes("pharmacist") || user.roles.includes("doctor"));

  return (
    <SessionContext.Provider value={{ user, meta }}>
      <div className="banner" role="note">
        Prototype with synthetic data only. Not for clinical use. A pharmacist makes every decision; the system never dispenses or substitutes.
      </div>
      <header className="topbar">
        <Link href={homeFor(user)} className="brand">
          <span className="brand-mark" aria-hidden>
            <svg width="16" height="16" viewBox="0 0 16 16"><circle cx="7" cy="7" r="4.2" fill="none" stroke="#fff" strokeWidth="1.8" /><path d="M10.2 10.2 14 14" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" /></svg>
          </span>
          PharmaLens
        </Link>
        <nav className="nav" aria-label="Main">
          {links.map((link) => (
            <Link key={link.href} href={link.href} className={pathname === link.href ? "active" : ""}>
              {link.label}
            </Link>
          ))}
        </nav>
        <div className="who">
          {meta && (
            <span className="muted small meta" title="Version of the rule files used for screening">
              Rules {meta.kb_version} · Reader: {meta.extractor}
            </span>
          )}
          {user.organisations && user.organisations.length > 1 ? (
            <select aria-label="Organisation" value={user.organisation?.organisation_id ?? ""} style={{ width: "auto" }}
              onChange={(e) => switchOrganisation(e.target.value)}>
              {user.organisations.map((o) => <option key={o.organisation_id} value={o.organisation_id}>{o.name}</option>)}
            </select>
          ) : user.organisation ? <span className="muted">{user.organisation.name}</span> : null}
          <span>{user.display_name}</span>
          <span className="role-chip">{user.role}</span>
          <button className="ghost" onClick={signOut}>Sign out</button>
        </div>
      </header>
      <main>
        {orgNotice && <div className="notice warn" role="status" style={{ marginBottom: "1rem" }}>{orgNotice}</div>}
        {!orgNotice && unlicensed && (
          <div className="notice warn" role="status" style={{ marginBottom: "1rem" }}>
            Your professional registration has not been verified yet. Until it is, you cannot ask for patient records or make dispensing decisions.
          </div>
        )}
        {children}
      </main>
    </SessionContext.Provider>
  );
}
