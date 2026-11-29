"use client";

// ⌘K: jump to a page, start a task, or find something the user can already open. It uses the same
// endpoints as the pages themselves, so it can never show more than they do.
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { IconSearch } from "@/components/icons";
import { api } from "@/lib/api";
import { KB_KIND, isClinician, isLicensedDoctor } from "@/lib/kb";
import type { NavGroup } from "@/lib/nav";
import type { KbListEntry, QueueRow, User } from "@/lib/types";

interface Result { id: string; group: string; label: string; detail?: string; href: string }

const PER_GROUP = 6;

function actionsFor(user: User): Result[] {
  const action = (label: string, href: string): Result => ({ id: `action:${href}`, group: "Actions", label, href });
  if (user.kind === "admin") {
    return [action("Add a knowledge-base entry", "/admin/kb/new"), action("Import knowledge-base data from CSV", "/admin/kb/import")];
  }
  if (user.kind !== "professional" || user.organisation?.status !== "verified") return [];
  return [
    ...(user.organisation.kind === "pharmacy" ? [action("Start a new prescription", "/new")] : []),
    ...(user.organisation.kind === "clinic" && user.roles.includes("doctor") ? [action("Write a prescription", "/erx/new")] : []),
    ...(isLicensedDoctor(user) ? [action("Suggest a knowledge-base entry", "/kb/suggest")] : []),
  ];
}

/** What this user can search. Lists are fetched once per opening and filtered here; the knowledge base and the
 * account list are searched by the server. A source the user is refused simply returns nothing. */
function useRemoteResults(user: User, query: string): { results: Result[]; searching: boolean } {
  const [results, setResults] = useState<Result[]>([]);
  const [searching, setSearching] = useState(false);
  const lists = useRef(new Map<string, Promise<unknown>>());

  useEffect(() => {
    const q = query.trim().toLowerCase();
    if (q.length < 2) { setResults([]); setSearching(false); return; }
    let stale = false;
    setSearching(true);

    function once<T>(path: string): Promise<T> {
      if (!lists.current.has(path)) lists.current.set(path, api<T>(path));
      return lists.current.get(path) as Promise<T>;
    }
    const matches = (...values: (string | null | undefined)[]) => values.some((v) => v?.toLowerCase().includes(q));

    const timer = setTimeout(() => {
      const sources: Promise<Result[]>[] = [];
      const verified = user.kind === "professional" && user.organisation?.status === "verified";
      if (verified) {
        sources.push(once<{ patient_id: string; name: string }[]>("/records").then((rows) =>
          rows.filter((r) => matches(r.name)).map((r) => (
            { id: `pt:${r.patient_id}`, group: "Patients", label: r.name, detail: "Consent in force", href: `/records/${r.patient_id}` }))));
      }
      if (verified && user.organisation?.kind === "pharmacy") {
        sources.push(once<QueueRow[]>("/prescriptions").then((rows) =>
          rows.filter((r) => matches(r.prescription_id, r.patient_name)).map((r) => (
            { id: r.prescription_id, group: "Prescriptions", label: r.prescription_id, detail: r.patient_name ?? "Patient not identified", href: `/rx/${r.prescription_id}` }))));
      }
      if (user.kind === "admin" || isClinician(user)) {
        const base = user.kind === "admin" ? "/admin/kb/entries" : "/kb";
        sources.push(api<{ entries: KbListEntry[] }>(`/kb/entries?q=${encodeURIComponent(q)}`).then((data) =>
          data.entries.map((e) => (
            { id: `kb:${e.kind}:${e.key}`, group: "Knowledge base", label: e.title, detail: `${KB_KIND[e.kind]} · ${e.key}`, href: `${base}/${e.kind}/${encodeURIComponent(e.key)}` }))));
      }
      if (user.kind === "admin") {
        sources.push(api<{ account_id: string; display_name: string; email: string }[]>(`/admin/accounts?q=${encodeURIComponent(q)}`).then((rows) =>
          rows.map((a) => (
            { id: a.account_id, group: "Accounts", label: a.display_name, detail: a.email, href: `/admin/accounts?q=${encodeURIComponent(a.email)}` }))));
        sources.push(once<{ organisation_id: string; name: string; licence_number: string; status: string }[]>("/admin/organisations").then((rows) =>
          rows.filter((o) => matches(o.name, o.licence_number)).map((o) => (
            { id: o.organisation_id, group: "Organisations", label: o.name, detail: `${o.licence_number} · ${o.status}`, href: "/admin#all-title" }))));
      }
      Promise.allSettled(sources).then((settled) => {
        if (stale) return;
        setResults(settled.flatMap((s) => (s.status === "fulfilled" ? s.value.slice(0, PER_GROUP) : [])));
        setSearching(false);
      });
    }, 200);
    return () => { stale = true; clearTimeout(timer); };
  }, [user, query]);

  return { results, searching };
}

export default function CommandPalette({ user, groups, onClose }: { user: User; groups: NavGroup[]; onClose: () => void }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const remote = useRemoteResults(user, query);

  const local = useMemo(() => {
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const pages: Result[] = groups.flatMap((g) => g.items.map((i) => (
      { id: `page:${i.href}`, group: "Pages", label: i.label, detail: g.label || undefined, href: i.href })));
    return [...pages, ...actionsFor(user)].filter((r) => words.every((w) => `${r.label} ${r.detail ?? ""}`.toLowerCase().includes(w)));
  }, [groups, user, query]);

  const results = useMemo(() => [...local, ...remote.results], [local, remote.results]);
  useEffect(() => { setCursor(0); }, [query]);
  useEffect(() => { list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" }); }, [cursor]);

  // Focus goes into the dialog and returns to where it was when it closes.
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    input.current?.focus();
    return () => before?.focus();
  }, []);

  function choose(result: Result | undefined) {
    if (!result) return;
    onClose();
    router.push(result.href);
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Escape") { e.preventDefault(); onClose(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); setCursor((c) => (results.length ? (c + 1) % results.length : 0)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setCursor((c) => (results.length ? (c - 1 + results.length) % results.length : 0)); }
    else if (e.key === "Enter") { e.preventDefault(); choose(results[cursor]); }
    else if (e.key === "Tab") e.preventDefault(); // the input is the only focusable thing; keep focus inside
  }

  return (
    <div className="palette-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Search" onKeyDown={onKeyDown}>
        <div className="palette-input">
          <IconSearch size={19} />
          <input ref={input} type="text" role="combobox" aria-expanded="true" aria-controls="palette-list" aria-autocomplete="list"
            aria-activedescendant={results[cursor] ? `palette-${cursor}` : undefined}
            aria-label="Search pages and records" placeholder="Search pages, actions and records…"
            value={query} onChange={(e) => setQuery(e.target.value)} />
          {remote.searching && <span className="spinner" aria-hidden />}
          <kbd>Esc</kbd>
        </div>
        <ul id="palette-list" role="listbox" aria-label="Results" ref={list}>
          {results.map((r, i) => (
            <li key={r.id} role="presentation">
              {r.group !== results[i - 1]?.group && <div className="palette-group">{r.group}</div>}
              <div id={`palette-${i}`} role="option" aria-selected={i === cursor} className="palette-item"
                onMouseMove={() => setCursor(i)} onClick={() => choose(r)}>
                <span>{r.label}</span>{r.detail && <span className="muted small">{r.detail}</span>}
              </div>
            </li>
          ))}
        </ul>
        {results.length === 0 && !remote.searching && <p className="muted palette-empty">Nothing matches “{query}”.</p>}
      </div>
    </div>
  );
}
