"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { EmptyRow } from "@/components/EmptyState";
import { OriginPill } from "@/components/KbBits";
import { SkeletonTableRows } from "@/components/Skeleton";
import { api } from "@/lib/api";
import { KB_KIND } from "@/lib/kb";
import type { KbListEntry } from "@/lib/types";

/** Search the live knowledge base. `base` is where an entry opens. */
export default function KbBrowser({ base, initialOrigin = "" }: { base: string; initialOrigin?: string }) {
  const [kind, setKind] = useState("");
  const [origin, setOrigin] = useState(initialOrigin);
  const [q, setQ] = useState("");
  const [data, setData] = useState<{ kb_version: string; entries: KbListEntry[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      const params = new URLSearchParams(Object.entries({ kind, origin, q }).filter(([, v]) => v.trim()));
      api<{ kb_version: string; entries: KbListEntry[] }>(`/kb/entries?${params}`)
        .then((d) => { setData(d); setError(null); }).catch((err) => setError(err.message));
    }, 250);
    return () => clearTimeout(timer);
  }, [kind, origin, q]);

  return (
    <div className="stack">
      <div className="form-grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(12rem, 1fr))" }}>
        <div>
          <label htmlFor="kb-q">Search</label>
          <input id="kb-q" type="text" value={q} placeholder="Name or ingredient" onChange={(e) => setQ(e.target.value)} />
        </div>
        <div>
          <label htmlFor="kb-kind">Type</label>
          <select id="kb-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">All</option>
            {Object.entries(KB_KIND).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="kb-origin">From</label>
          <select id="kb-origin" value={origin} onChange={(e) => setOrigin(e.target.value)}>
            <option value="">Everything live</option>
            <option value="curated">Curated files</option>
            <option value="community">Community</option>
            <option value="admin">Administrator</option>
            <option value="retired">Removed</option>
          </select>
        </div>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="card flush table-scroll">
        <table>
          <thead><tr><th>Entry</th><th>Type</th><th>From</th><th>Flags</th></tr></thead>
          <tbody>
            {data === null && !error && <SkeletonTableRows cols={4} />}
            {data?.entries.length === 0 && <EmptyRow cols={4} title="Nothing matches" hint="Try another name or ingredient, or change the filters." />}
            {data?.entries.map((e) => (
              <tr key={`${e.kind}:${e.key}`}>
                <td>
                  <Link href={`${base}/${e.kind}/${encodeURIComponent(e.key)}`}>{e.title}</Link> <span className="mono small muted">{e.key}</span>
                  <div className="muted small">{e.subtitle}</div>
                </td>
                <td className="small">{KB_KIND[e.kind]}</td>
                <td><OriginPill origin={e.origin} /></td>
                <td>{e.open_flags ? <span className="pill moderate">{e.open_flags} open</span> : <span className="muted">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data && <p className="muted small">{data.entries.length} shown · knowledge base version <span className="mono">{data.kb_version}</span></p>}
    </div>
  );
}
