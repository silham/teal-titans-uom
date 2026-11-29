"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import FlagButton from "@/components/FlagButton";
import KbDirectForm from "@/components/KbDirectForm";
import KbEvidence from "@/components/KbEvidence";
import { EntryFields, FlagText, OriginPill } from "@/components/KbBits";
import { PageSkeleton } from "@/components/Skeleton";
import { ApiError, api, formatTime, postJson } from "@/lib/api";
import { KB_KIND, emptyBody } from "@/lib/kb";
import type { KbAnyKind, KbEntryDetail, KbFlag, KbKind, KbOptions } from "@/lib/types";
import PageHead from "@/components/PageHead";
import { IconKnowledge } from "@/components/icons";

/** One entry: what it says, its flags and history. Administrators change it here; clinicians flag it. */
export default function KbEntryView({ kind, entryKey, admin, canSuggest }: {
  kind: KbAnyKind; entryKey: string; admin?: boolean; canSuggest?: boolean;
}) {
  const [entry, setEntry] = useState<KbEntryDetail | null>(null);
  const [options, setOptions] = useState<KbOptions | null>(null);
  const [editing, setEditing] = useState<{ action: "change" | "retire"; flagId?: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const back = admin ? "/admin/kb" : "/kb";

  const load = useCallback(() => {
    api<KbEntryDetail>(`/kb/entries/${kind}/${encodeURIComponent(entryKey)}`)
      .then((d) => { setEntry(d); setError(null); }).catch((err) => setError(err.message));
  }, [kind, entryKey]);
  useEffect(load, [load]);
  useEffect(() => { if (admin) api<KbOptions>("/kb/options").then(setOptions).catch(() => undefined); }, [admin]);

  async function closeFlag(flag: KbFlag, action: "dismiss" | "resolve") {
    const resolution = window.prompt(action === "dismiss" ? "Why no change is needed (sent to the person who flagged it):" : "What was done (sent to the person who flagged it):");
    if (!resolution?.trim()) return;
    try {
      await postJson(`/admin/kb/flags/${flag.flag_id}/resolve`, { action, resolution: resolution.trim() });
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  if (!entry) {
    return (
      <div className="stack">
        <p className="small"><Link href={back}>← Knowledge base</Link></p>
        {error ? <div className="notice error" role="alert">{error}</div> : <PageSkeleton />}
      </div>
    );
  }
  const latest = entry.history[0];
  const checked = admin ? entry.history.find((h) => h.ai_check)?.ai_check : null;
  return (
    <div className="stack">
      <div>
        <p className="small" style={{ margin: 0 }}><Link href={back}>← Knowledge base</Link></p>
        <PageHead icon={<IconKnowledge size={26} />} title={entry.title} subtitle={
          <div className="row">
            <span className="pill neutral">{KB_KIND[entry.kind]}</span>
            <span className="mono small">{entry.key}</span>
            {entry.retired ? <span className="pill major">Removed from screening</span> : <OriginPill origin={entry.origin} />}
          </div>
        } />
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      {notice && <div className="notice info" role="status">{notice}</div>}
      {entry.body && <div className="card flush table-scroll"><EntryFields body={entry.body} /></div>}

      {entry.editable && (
        <div className="row">
          {admin && !editing && <button type="button" className="primary" onClick={() => setEditing({ action: "change" })}>{entry.retired ? "Restore" : "Correct this entry"}</button>}
          {admin && !editing && !entry.retired && <button type="button" onClick={() => setEditing({ action: "retire" })}>Remove</button>}
          {canSuggest && !entry.retired && <Link className="button" href={`/kb/suggest?kind=${entry.kind}&key=${encodeURIComponent(entry.key)}`}>Suggest a correction</Link>}
        </div>
      )}
      {!admin && !entry.retired && <FlagButton target={{ target_type: "entry", kind: entry.kind, key: entry.key }} onRaised={load} />}
      {!entry.editable && <p className="muted small">Duplicate rules are maintained in the curated files. You can still flag a problem with one.</p>}

      {admin && editing && entry.editable && (
        <section className="card">
          <h2 style={{ marginTop: 0 }}>{editing.action === "retire" ? "Remove this entry" : "Correct this entry"}</h2>
          {editing.flagId && <p className="notice info">Saving this also closes the flag it answers.</p>}
          <KbDirectForm key={`${editing.action}:${editing.flagId ?? ""}`} kind={entry.kind as KbKind} action={editing.action} entryKey={entry.key}
            initial={entry.body ?? (latest && latest.op !== "retire" ? latest.body : entry.history.find((h) => h.op !== "retire")?.body) ?? { ...emptyBody(entry.kind as KbKind), ...(entry.kind === "allergy_class" ? { name: entry.key } : {}) }}
            options={options} flagId={editing.flagId} onCancel={() => setEditing(null)}
            onSaved={(r) => { setEditing(null); setNotice(`Saved. Screening now uses version ${r.kb_version}.`); load(); }} />
        </section>
      )}

      {entry.flags.length > 0 && (
        <section className="card">
          <h2 style={{ marginTop: 0 }}>Open flags</h2>
          <ul className="erx-lines">
            {entry.flags.map((f) => (
              <li key={f.flag_id}>
                <FlagText flag={f} />
                {admin && (
                  <div className="row" style={{ marginTop: "0.4rem" }}>
                    {entry.editable && <button type="button" className="tiny primary" onClick={() => setEditing({ action: "change", flagId: f.flag_id })}>Correct the entry</button>}
                    <button type="button" className="tiny" onClick={() => closeFlag(f, "resolve")}>Mark resolved</button>
                    <button type="button" className="tiny" onClick={() => closeFlag(f, "dismiss")}>Dismiss</button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {checked && <section className="card"><h2 style={{ marginTop: 0 }}>Evidence check</h2><KbEvidence check={checked} /></section>}

      {entry.history.length > 0 && (
        <section className="card">
          <h2 style={{ marginTop: 0 }}>Changes to this entry</h2>
          <ul className="erx-lines">
            {entry.history.map((h) => (
              <li key={h.entry_id}>
                <strong>{h.op === "retire" ? "Removed" : h.op === "add" ? "Added" : "Changed"}</strong> {formatTime(h.created_at)} · {h.origin}
                {h.superseded_at ? <span className="muted"> · replaced {formatTime(h.superseded_at)}</span> : <span className="pill ok" style={{ marginLeft: "0.4rem" }}>Live</span>}
                {admin && <div className="muted small">{[h.created_by_name, h.reason].filter(Boolean).join(": ")}</div>}
                {h.proposal_id && <div className="small"><Link href={`${back}/proposals/${h.proposal_id}`}>The suggestion behind it</Link></div>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
