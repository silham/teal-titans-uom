"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { FlagText, ProposalStatus } from "@/components/KbBits";
import { EmptyRow, EmptyState } from "@/components/EmptyState";
import PageHead from "@/components/PageHead";
import Shell, { useSession } from "@/components/Shell";
import { SkeletonCard, SkeletonTableRows } from "@/components/Skeleton";
import { IconKnowledge } from "@/components/icons";
import { api, formatTime } from "@/lib/api";
import { KB_ACTION, KB_KIND, isLicensedDoctor } from "@/lib/kb";
import type { KbFlag, KbProposalSummary } from "@/lib/types";

type Tab = "to_review" | "mine" | "open" | "flags";

function Reviews() {
  const { user } = useSession();
  const doctor = isLicensedDoctor(user);
  const [tab, setTab] = useState<Tab>(doctor ? "to_review" : "open");
  const [rows, setRows] = useState<KbProposalSummary[] | null>(null);
  const [flags, setFlags] = useState<KbFlag[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setRows(null);
    setError(null);
    if (tab === "flags") api<KbFlag[]>("/kb/flags").then(setFlags).catch((err) => setError(err.message));
    else api<KbProposalSummary[]>(`/kb/proposals?scope=${tab}`).then(setRows).catch((err) => setError(err.message));
  }, [tab]);

  const tabs: [Tab, string][] = [
    ...(doctor ? [["to_review", "For me to review"], ["mine", "My suggestions"]] as [Tab, string][] : []),
    ["open", "All open suggestions"], ["flags", "My flags"],
  ];
  return (
    <div className="stack">
      <PageHead icon={<IconKnowledge size={26} />} title="Suggestions and reviews"
        actions={<Link className="button" href="/kb">← Knowledge base</Link>} />
      <div className="tabs" role="tablist">
        {tabs.map(([value, label]) => <button key={value} type="button" role="tab" aria-selected={tab === value} className={tab === value ? "active" : ""} onClick={() => setTab(value)}>{label}</button>)}
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      {tab === "flags" ? (
        flags === null && !error ? <SkeletonCard /> : <div className="card">
          {flags?.length === 0 && <EmptyState title="You have not flagged anything" />}
          <ul className="erx-lines">
            {flags?.map((f) => (
              <li key={f.flag_id}>
                <Link href={f.proposal_id ? `/kb/proposals/${f.proposal_id}` : `/kb/${f.kind}/${encodeURIComponent(f.key ?? "")}`}>{f.proposal_title ?? f.key}</Link>{" "}
                <span className={`pill ${f.status === "open" ? "busy" : "neutral"}`}>{f.status}</span>
                <FlagText flag={f} />
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <div className="card flush table-scroll">
          <table>
            <thead><tr><th>Suggestion</th><th>Status</th><th>Reviews</th><th>Made</th></tr></thead>
            <tbody>
              {rows === null && !error && <SkeletonTableRows cols={4} />}
              {rows?.length === 0 && <EmptyRow cols={4} title="No suggestions here" />}
              {rows?.map((p) => (
                <tr key={p.proposal_id}>
                  <td>
                    <Link href={`/kb/proposals/${p.proposal_id}`}>{p.title}</Link>
                    {p.invited && <span className="pill moderate" style={{ marginLeft: "0.4rem" }}>You were asked</span>}
                    <div className="muted small">{KB_ACTION[p.action]} · {KB_KIND[p.kind]}{p.open_flags ? ` · ${p.open_flags} flag(s)` : ""}</div>
                  </td>
                  <td><ProposalStatus status={p.status} /></td>
                  <td>{p.review_count}</td>
                  <td className="small">{formatTime(p.created_at)}</td>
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
  return <Shell><Reviews /></Shell>;
}
