"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Meta, User } from "@/lib/types";

const SessionContext = createContext<{ user: User; meta: Meta | null } | null>(null);

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <Shell>");
  return value;
}

export default function Shell({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    api<User>("/auth/me").then(setUser).catch(() => router.replace("/login"));
    api<Meta>("/meta").then(setMeta).catch(() => undefined);
  }, [router]);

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

  const links = [
    { href: "/", label: "Queue" },
    { href: "/new", label: "New prescription" },
    ...(user.role === "pharmacist" ? [{ href: "/audit", label: "Audit log" }] : []),
  ];

  return (
    <SessionContext.Provider value={{ user, meta }}>
      <div className="banner" role="note">
        Prototype with synthetic data only. Not for clinical use. A pharmacist makes every decision; the system never dispenses or substitutes.
      </div>
      <header className="topbar">
        <Link href="/" className="brand">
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
            <span className="muted small" title="Version of the rule files used for screening">
              Rules {meta.kb_version} · Reader: {meta.extractor}
            </span>
          )}
          <span>{user.display_name}</span>
          <span className="role-chip">{user.role}</span>
          <button className="ghost" onClick={signOut}>Sign out</button>
        </div>
      </header>
      <main>{children}</main>
    </SessionContext.Provider>
  );
}
