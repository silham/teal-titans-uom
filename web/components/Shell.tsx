"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, postJson } from "@/lib/api";
import BrandMark from "@/components/BrandMark";
import CommandPalette from "@/components/CommandPalette";
import { PageSkeleton, Skeleton } from "@/components/Skeleton";
import { IconChevronDown, IconClose, IconLogout, IconMenu, IconSearch, IconSidebar } from "@/components/icons";
import { activeHref, homeFor, navFor, roleLabel, type NavCounts } from "@/lib/nav";
import type { Meta, User } from "@/lib/types";

const SessionContext = createContext<{ user: User; meta: Meta | null } | null>(null);

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <Shell>");
  return value;
}

type Area = "work" | "admin" | "patient";

// Every page mounts its own Shell, so what the last one learned is kept here to show the next page at once
// (and then re-checked). Only effects write to it, so it stays empty on the server.
const cache: { user: User | null; meta: Meta | null; counts: NavCounts; collapsed: boolean } =
  { user: null, meta: null, counts: {}, collapsed: false };

/** Forget the signed-in user: call when signing in, signing out or switching organisation. */
export function clearSession() {
  cache.user = null;
  cache.meta = null;
  cache.counts = {};
}

const SIDEBAR_KEY = "pl.sidebar";

// Pages that only a pharmacy uses; a clinic is sent to its patients instead.
const PHARMACY_ONLY = new Set(["/queue", "/new", "/audit", "/phones"]);

/** Where to send a user who may not see this page, or null if they may. */
function redirectFor(user: User, area: Area, pathname: string): string | null {
  const expected: Area = user.kind === "admin" ? "admin" : user.kind === "patient" ? "patient" : "work";
  if (expected !== area) return homeFor(user);
  if (user.organisation?.kind === "clinic" && (PHARMACY_ONLY.has(pathname) || pathname.startsWith("/rx/"))) return homeFor(user);
  if (user.organisation?.kind === "pharmacy" && pathname.startsWith("/erx")) return homeFor(user);
  return null;
}

const ORG_NOTICE: Record<string, string> = {
  pending: "Your organisation is waiting for a PharmaLens administrator to check its licence. You can add your team meanwhile; patient records stay closed until it is verified.",
  rejected: "Your organisation's registration was not approved. Contact PharmaLens support.",
  suspended: "Your organisation is suspended. Contact PharmaLens support.",
};

function UserMenu({ user, meta, onSwitch, onSignOut }: {
  user: User; meta: Meta | null; onSwitch: (organisationId: string) => void; onSignOut: () => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const outside = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const escape = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("mousedown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);

  const initials = user.display_name.split(/\s+/).filter((w) => /^\p{L}/u.test(w)).slice(0, 2).map((w) => w.charAt(0).toUpperCase()).join("");
  return (
    <div className="user-menu" ref={box}>
      <button type="button" className="user-button" aria-expanded={open} aria-haspopup="true" onClick={() => setOpen(!open)}>
        <span className="avatar" aria-hidden>{initials}</span>
        <span className="user-name hide-sm">{user.display_name}</span>
        <span className="role-chip hide-sm">{roleLabel(user.role)}</span>
        <IconChevronDown size={15} />
      </button>
      {open && (
        <div className="menu-panel">
          <div className="menu-section">
            <strong>{user.display_name}</strong>
            <div className="muted small">{roleLabel(user.role)}{user.organisation ? ` · ${user.organisation.name}` : ""}</div>
          </div>
          {user.organisations && user.organisations.length > 1 && (
            <div className="menu-section">
              <label htmlFor="org-switch">Organisation</label>
              <select id="org-switch" value={user.organisation?.organisation_id ?? ""} onChange={(e) => onSwitch(e.target.value)}>
                {user.organisations.map((o) => <option key={o.organisation_id} value={o.organisation_id}>{o.name}</option>)}
              </select>
            </div>
          )}
          {user.kind === "admin" && meta && (
            <div className="menu-section">
              <label>About</label>
              <dl className="about">
                <dt>Rules version</dt><dd className="mono">{meta.kb_version}</dd>
                <dt>Prescription reader</dt><dd>{meta.extractor}</dd>
                <dt>In the rules</dt>
                <dd>{meta.rule_counts.drugs} medicines, {meta.rule_counts.interactions} interactions, {meta.rule_counts.allergy_classes} allergy classes</dd>
              </dl>
            </div>
          )}
          <button type="button" className="menu-item" onClick={onSignOut}><IconLogout size={17} /> Sign out</button>
        </div>
      )}
    </div>
  );
}

export default function Shell({ children, area = "work" }: { children: React.ReactNode; area?: Area }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(() => (cache.user && !redirectFor(cache.user, area, pathname) ? cache.user : null));
  const [meta, setMeta] = useState<Meta | null>(cache.meta);
  const [counts, setCounts] = useState<NavCounts>(cache.counts);
  const [collapsed, setCollapsed] = useState(cache.collapsed);
  const [menuOpen, setMenuOpen] = useState(false);
  const [searching, setSearching] = useState(false);

  useEffect(() => {
    api<User>("/auth/me").then((me) => {
      cache.user = me;
      const elsewhere = redirectFor(me, area, pathname);
      if (elsewhere) { router.replace(elsewhere); return; }
      setUser(me);
    }).catch(() => { clearSession(); router.replace("/login"); });
    api<Meta>("/meta").then((m) => { cache.meta = m; setMeta(m); }).catch(() => undefined);
  }, [router, area, pathname]);

  const signedIn = user?.account_id;
  useEffect(() => {
    if (!signedIn) return;
    const load = () => api<NavCounts>("/nav/counts").then((c) => { cache.counts = c; setCounts(c); }).catch(() => undefined);
    load();
    const timer = setInterval(load, 60_000);
    return () => clearInterval(timer);
  }, [signedIn, pathname]);

  useEffect(() => { setMenuOpen(false); setSearching(false); }, [pathname]);

  useEffect(() => {
    try { cache.collapsed = window.localStorage.getItem(SIDEBAR_KEY) === "collapsed"; } catch { /* storage blocked */ }
    setCollapsed(cache.collapsed);
  }, []);

  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearching((s) => !s); }
    };
    document.addEventListener("keydown", shortcut);
    return () => document.removeEventListener("keydown", shortcut);
  }, []);

  const groups = useMemo(() => (user ? navFor(user) : []), [user]);
  const active = activeHref(groups, pathname);

  function toggleSidebar() {
    cache.collapsed = !collapsed;
    setCollapsed(cache.collapsed);
    try { window.localStorage.setItem(SIDEBAR_KEY, cache.collapsed ? "collapsed" : "open"); } catch { /* storage blocked */ }
  }

  async function switchOrganisation(organisationId: string) {
    await postJson("/auth/organisation", { organisation_id: organisationId }).catch(() => undefined);
    window.location.href = "/queue";
  }

  async function signOut() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    clearSession();
    router.replace("/login");
  }

  const orgNotice = user?.kind === "professional" && user.organisation ? ORG_NOTICE[user.organisation.status] : null;
  const unlicensed = user?.kind === "professional" && !user.licence_verified
    && (user.roles.includes("pharmacist") || user.roles.includes("doctor"));

  return (
    <div className="app" data-collapsed={collapsed || undefined}>
      <a href="#content" className="skip-link">Skip to content</a>
      {menuOpen && <div className="app-backdrop" onClick={() => setMenuOpen(false)} aria-hidden />}
      <aside className={`sidebar ${menuOpen ? "open" : ""}`} aria-label="Main navigation">
        <div className="sidebar-top">
          <Link href={user ? homeFor(user) : "/"} className="brand" aria-label="PharmaLens home"><BrandMark /> <span className="side-text">PharmaLens</span></Link>
          <button className="icon-btn side-close" aria-label="Close menu" onClick={() => setMenuOpen(false)}><IconClose size={18} /></button>
        </div>
        <nav className="side-nav" aria-label="Sections">
          {!user && (
            <div className="side-skeleton" aria-hidden>
              {Array.from({ length: 5 }, (_, i) => <Skeleton key={i} height={36} radius={12} />)}
            </div>
          )}
          {groups.map((group) => (
            <div className="side-group" key={group.label || "main"}>
              {group.label && <div className="side-heading">{group.label}</div>}
              {group.items.map(({ href, label, icon: Icon, badge }) => {
                const count = badge ? counts[badge] ?? 0 : 0;
                return (
                  <Link key={href} href={href} className={`side-link ${active === href ? "active" : ""}`}
                    aria-current={active === href ? "page" : undefined} title={collapsed ? label : undefined}
                    aria-label={count ? `${label}, ${count} waiting` : label}>
                    <Icon size={19} /><span className="side-text">{label}</span>
                    {count > 0 && <span className="side-badge" aria-hidden>{count > 99 ? "99+" : count}</span>}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>
        <div className="sidebar-foot">
          <button type="button" className="side-link side-toggle" onClick={toggleSidebar} aria-pressed={collapsed}
            title={collapsed ? "Expand sidebar" : undefined} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            <IconSidebar size={19} /><span className="side-text">Collapse</span>
          </button>
        </div>
      </aside>

      <div className="app-body">
        <header className="app-topbar">
          <button className="icon-btn hamburger" aria-label="Open menu" onClick={() => setMenuOpen(true)}><IconMenu size={20} /></button>
          {user && (
            <button type="button" className="search-button" onClick={() => setSearching(true)} aria-label="Search">
              <IconSearch size={17} /><span className="hide-sm">Search or jump to…</span><kbd className="hide-sm">⌘K</kbd>
            </button>
          )}
          <div className="who">
            {user?.organisation && <span className="muted hide-sm">{user.organisation.name}</span>}
            {user ? <UserMenu user={user} meta={meta} onSwitch={switchOrganisation} onSignOut={signOut} />
              : <Skeleton width={150} height={36} radius={999} />}
          </div>
        </header>
        <main id="content">
          {!user ? <PageSkeleton stats={4} /> : (
            <SessionContext.Provider value={{ user, meta }}>
              {orgNotice && <div className="notice warn" role="status" style={{ marginBottom: "1rem" }}>{orgNotice}</div>}
              {!orgNotice && unlicensed && (
                <div className="notice warn" role="status" style={{ marginBottom: "1rem" }}>
                  Your professional registration has not been verified yet. Until it is, you cannot ask for patient records or make dispensing decisions.
                </div>
              )}
              {children}
            </SessionContext.Provider>
          )}
        </main>
      </div>
      {user && searching && <CommandPalette user={user} groups={groups} onClose={() => setSearching(false)} />}
    </div>
  );
}
