"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import KbBrowser from "@/components/KbBrowser";
import { FlagText, ProposalStatus } from "@/components/KbBits";
import PageHead from "@/components/PageHead";
import Shell from "@/components/Shell";
import { EmptyRow, EmptyState } from "@/components/EmptyState";
import { SkeletonCard, SkeletonTableRows } from "@/components/Skeleton";
import { IconKnowledge, IconUpload } from "@/components/icons";
import { ApiError, api, formatTime, postJson } from "@/lib/api";
import { AI_VERDICT, KB_ACTION, KB_KIND } from "@/lib/kb";
import type { KbFlag, KbImport, KbProposalSummary } from "@/lib/types";

interface Problem { entry_id: string; problem: string; kind: string; key: string }
const TABS = [
  ["awaiting_admin", "To decide"], ["peer_declined", "Declined by reviewers"], ["peer_review", "In peer review"],
  ["flags", "Flags"], ["entries", "Entries"], ["decided", "Decided"], ["imports", "Imports"], ["problems", "Left out"],
] as const;
type Tab = (typeof TABS)[number][0];

function Imports() {
  const [rows, setRows] = useState<KbImport[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<KbImport[]>("/admin/kb/imports").then(setRows).catch((err) => setError(err.message)); }, []);
  if (error) return <div className="notice error" role="alert">{error}</div>;
  return (
    <div className="card flush table-scroll">
      <table>
        <thead><tr><th>Import</th><th>Files</th><th>Changes</th><th>Rules version</th></tr></thead>
        <tbody>
          {rows === null && <SkeletonTableRows cols={4} rows={3} />}
          {rows?.length === 0 && (
            <EmptyRow cols={4} icon={<IconUpload size={22} />} title="Nothing imported yet" hint="Load many entries at once from CSV files."
              action={<Link className="button" href="/admin/kb/import">Import CSV</Link>} />
          )}
          {rows?.map((r) => (
            <tr key={r.import_id}>
              <td>{r.reason}<div className="muted small">{[r.created_by_name, formatTime(r.created_at)].filter(Boolean).join(" · ")} · <span className="mono">{r.import_id}</span></div></td>
              <td className="small">{r.files.map((f) => <div key={f.kind}>{f.name} ({f.rows})</div>)}</td>
              <td className="small">{r.counts.add} added · {r.counts.replace} replaced · {r.counts.unchanged} unchanged</td>
              <td className="mono small">{r.kb_version_after}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AdminKnowledge() {
  const params = useSearchParams();
  const wanted = params.get("tab");
  const [tab, setTab] = useState<Tab>(() => TABS.find(([value]) => value === wanted)?.[0] ?? "awaiting_admin");
  const [rows, setRows] = useState<KbProposalSummary[] | null>(null);
  const [flags, setFlags] = useState<KbFlag[] | null>(null);
  const [problems, setProblems] = useState<Problem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadCounts = useCallback(() => {
    api<KbFlag[]>("/admin/kb/flags").then(setFlags).catch((err) => setError(err.message));
    api<Problem[]>("/admin/kb/problems").then(setProblems).catch(() => undefined);
  }, []);
  useEffect(loadCounts, [loadCounts]);
  useEffect(() => {
    setRows(null);
    if (tab === "flags" || tab === "entries" || tab === "problems" || tab === "imports") return;
    api<KbProposalSummary[]>(`/admin/kb/proposals?status=${tab}`).then(setRows).catch((err) => setError(err.message));
  }, [tab]);

  async function closeFlag(flag: KbFlag, action: "dismiss" | "resolve") {
    const resolution = window.prompt("Note for the person who flagged it:");
    if (!resolution?.trim()) return;
    try {
      await postJson(`/admin/kb/flags/${flag.flag_id}/resolve`, { action, resolution: resolution.trim() });
      loadCounts();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  const count: Partial<Record<Tab, number>> = { flags: flags?.length, problems: problems?.length };
  return (
    <div className="stack">
      <PageHead icon={<IconKnowledge size={26} />} title="Knowledge base"
        subtitle="Decide on suggestions, answer flags and keep the entries screening uses. Approved changes take effect at once."
        actions={<>
          <Link className="button" href="/admin/kb/import"><IconUpload size={17} /> Import CSV</Link>
          <Link className="button primary" href="/admin/kb/new">Add an entry</Link>
        </>} />
      <div className="tabs" role="tablist">
        {TABS.map(([value, label]) => (
          <button key={value} type="button" role="tab" aria-selected={tab === value} className={tab === value ? "active" : ""} onClick={() => setTab(value)}>
            {label}{count[value] ? ` (${count[value]})` : ""}
          </button>
        ))}
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      {tab === "entries" ? <KbBrowser base="/admin/kb/entries" initialOrigin={params.get("origin") ?? ""} /> : tab === "imports" ? <Imports /> : tab === "flags" ? (
        flags === null ? <SkeletonCard /> : <div className="card">
          {flags.length === 0 && <EmptyState title="No open flags" />}
          <ul className="erx-lines">
            {flags.map((f) => (
              <li key={f.flag_id}>
                <Link href={f.proposal_id ? `/admin/kb/proposals/${f.proposal_id}` : `/admin/kb/entries/${f.kind}/${encodeURIComponent(f.key ?? "")}`}>
                  {f.proposal_title ?? `${KB_KIND[f.kind!]} ${f.key}`}
                </Link>
                <FlagText flag={f} />
                <div className="row" style={{ marginTop: "0.4rem" }}>
                  <button type="button" className="tiny" onClick={() => closeFlag(f, "resolve")}>Mark resolved</button>
                  <button type="button" className="tiny" onClick={() => closeFlag(f, "dismiss")}>Dismiss</button>
                </div>
              </li>
            ))}
          </ul>
        </div>
      ) : tab === "problems" ? (
        problems === null ? <SkeletonCard /> : <div className="card">
          <p className="muted">Approved entries that no longer fit the curated files. Screening is not using them: correct or remove each one.</p>
          {problems.length === 0 && <p>None.</p>}
          <ul className="erx-lines">
            {problems.map((p) => (
              <li key={p.entry_id}><Link href={`/admin/kb/entries/${p.kind}/${encodeURIComponent(p.key)}`}>{p.kind.replace("_", " ")} {p.key}</Link><div>{p.problem}</div></li>
            ))}
          </ul>
        </div>
      ) : (
        <div className="card flush table-scroll">
          <table>
            <thead><tr><th>Suggestion</th><th>From</th><th>Reviews</th><th>AI check</th><th>Status</th></tr></thead>
            <tbody>
              {rows === null && !error && <SkeletonTableRows cols={5} />}
              {rows?.length === 0 && <EmptyRow cols={5} title="Nothing waiting here" />}
              {rows?.map((p) => (
                <tr key={p.proposal_id}>
                  <td>
                    <Link href={`/admin/kb/proposals/${p.proposal_id}`}>{p.title}</Link>
                    <div className="muted small">{KB_ACTION[p.action]} · {KB_KIND[p.kind]} · {formatTime(p.created_at)}{p.open_flags ? ` · ${p.open_flags} flag(s)` : ""}</div>
                  </td>
                  <td className="small">{p.proposer_name}<div className="muted">{p.organisation_name}</div></td>
                  <td className="small">{p.review_count ? `${p.agree_count} agree · ${p.disagree_count} disagree · ${p.review_count} in all` : "None"}</td>
                  <td>{p.ai_verdict ? <span className={`pill ${AI_VERDICT[p.ai_verdict].pill}`}>{AI_VERDICT[p.ai_verdict].label}</span> : <span className="muted">—</span>}</td>
                  <td><ProposalStatus status={p.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function Page() {
  return <Shell area="admin"><Suspense><AdminKnowledge /></Suspense></Shell>;
}
