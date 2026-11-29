"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import FlagButton from "@/components/FlagButton";
import KbEntryForm from "@/components/KbEntryForm";
import KbEvidence from "@/components/KbEvidence";
import { EntryFields, FlagText, PreviewView, ProposalStatus } from "@/components/KbBits";
import { PageSkeleton } from "@/components/Skeleton";
import { ApiError, api, formatTime, postJson } from "@/lib/api";
import { KB_ACTION, KB_KIND, PEER_OUTCOME } from "@/lib/kb";
import type { KbBody, KbFlag, KbOptions, KbPreview, KbProposal } from "@/lib/types";
import PageHead from "@/components/PageHead";
import { IconKnowledge } from "@/components/icons";

const VERDICT = { agree: ["ok", "Agrees"], disagree: ["major", "Disagrees"], unsure: ["review", "Unsure"] } as const;
const OPEN = ["peer_review", "awaiting_admin", "peer_declined"];

function ReviewForm({ id, onDone }: { id: string; onDone: () => void }) {
  const [verdict, setVerdict] = useState("");
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    try {
      await postJson(`/kb/proposals/${id}/reviews`, { verdict, comment: comment.trim() || null });
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  return (
    <form className="card stack" onSubmit={submit}>
      <h2 style={{ marginTop: 0 }}>Your review</h2>
      <p className="muted small">You will see what other reviewers and the AI check concluded after you send yours.</p>
      <fieldset>
        <legend>Should this be added to screening?</legend>
        {[["agree", "I agree with it"], ["disagree", "I disagree"], ["unsure", "I am not sure"]].map(([value, label]) => (
          <label key={value} className="choice"><input type="radio" name="verdict" value={value} checked={verdict === value} onChange={() => setVerdict(value)} /> {label}</label>
        ))}
      </fieldset>
      <div>
        <label htmlFor="review-comment">Comment {verdict === "disagree" ? "(required)" : "(optional)"} — no patient details</label>
        <textarea id="review-comment" value={comment} maxLength={1000} onChange={(e) => setComment(e.target.value)} />
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div><button type="submit" className="primary" disabled={!verdict || (verdict === "disagree" && !comment.trim())}>Send review</button></div>
    </form>
  );
}

function DecisionForm({ proposal, onDone }: { proposal: KbProposal; onDone: (message: string) => void }) {
  const [reason, setReason] = useState("");
  const [edited, setEdited] = useState<KbBody | null>(null);
  const [options, setOptions] = useState<KbOptions | null>(null);
  const [preview, setPreview] = useState<KbPreview | null>(null);
  const [seen, setSeen] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const shown = preview ?? proposal.preview ?? null;
  const stale = edited !== null && preview === null;
  const needsSeen = !!shown?.impact?.changed_cases.length;
  const canApprove = proposal.status !== "peer_review" && !stale && !!shown?.ok && (!needsSeen || seen)
    && (proposal.status !== "peer_declined" || !!reason.trim());

  async function recheck() {
    setError(null);
    try {
      setPreview(await postJson<KbPreview>("/admin/kb/preview", { kind: proposal.kind, action: proposal.action, target_key: proposal.action === "add" ? null : proposal.target_key, body: edited }));
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "Could not reach the server."));
    }
  }

  async function decide(action: "approve" | "reject" | "return") {
    setBusy(true);
    setError(null);
    try {
      await postJson(`/admin/kb/proposals/${proposal.proposal_id}/decision`, {
        action, reason: reason.trim() || null, body: action === "approve" ? edited : null, impact_acknowledged: seen,
      });
      onDone(action === "approve" ? "Approved. It is now part of screening." : action === "reject" ? "Rejected." : "Sent back for changes.");
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "Could not reach the server."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stack">
      <h2 style={{ marginTop: 0 }}>Decision</h2>
      {shown && <PreviewView preview={shown} />}
      {proposal.action !== "retire" && edited === null && (
        <div><button type="button" onClick={() => { setEdited(proposal.body); api<KbOptions>("/kb/options").then(setOptions).catch(() => undefined); }}>Edit before approving</button></div>
      )}
      {edited !== null && (
        <>
          <KbEntryForm kind={proposal.kind} value={edited} options={options} lockName={proposal.action === "change"}
            onChange={(b) => { setEdited(b); setPreview(null); setSeen(false); }} />
          <div className="row">
            <button type="button" onClick={recheck}>Check my edits</button>
            <button type="button" onClick={() => { setEdited(null); setPreview(null); setSeen(false); }}>Discard edits</button>
          </div>
        </>
      )}
      <div>
        <label htmlFor="decision-reason">Reason (sent to the proposer; required to reject or return{proposal.status === "peer_declined" ? ", or to approve against the reviewers" : ""})</label>
        <textarea id="decision-reason" value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} />
      </div>
      {needsSeen && <label className="choice"><input type="checkbox" checked={seen} onChange={(e) => setSeen(e.target.checked)} /> I have seen how screening results change.</label>}
      {proposal.status === "peer_review" && <p className="muted small">Peer review is still open, so this cannot be approved yet.</p>}
      {error && <div className="notice error" role="alert">{error.message}{error.problems.length > 0 && <ul>{error.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</div>}
      <div className="row">
        <button type="button" className="primary" disabled={busy || !canApprove} onClick={() => decide("approve")}>Approve and make live</button>
        <button type="button" disabled={busy || !reason.trim()} onClick={() => decide("return")}>Return for changes</button>
        <button type="button" disabled={busy || !reason.trim()} onClick={() => decide("reject")}>Reject</button>
      </div>
    </section>
  );
}

export default function KbProposalView({ id, admin, doctor }: { id: string; admin?: boolean; doctor?: boolean }) {
  const [proposal, setProposal] = useState<KbProposal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const back = admin ? "/admin/kb" : "/kb/review";

  const load = useCallback(() => {
    api<KbProposal>(`/kb/proposals/${id}`).then((p) => { setProposal(p); setError(null); }).catch((err) => setError(err.message));
  }, [id]);
  useEffect(load, [load]);
  // The evidence is gathered in the background just after a suggestion is made.
  useEffect(() => {
    if (!proposal || proposal.ai_check || !OPEN.includes(proposal.status)) return;
    const timer = setTimeout(load, 4000);
    return () => clearTimeout(timer);
  }, [proposal, load]);

  async function act(run: () => Promise<unknown>) {
    try {
      await run();
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  function closeFlag(flag: KbFlag, action: "dismiss" | "resolve") {
    const resolution = window.prompt("Note for the person who flagged it:");
    if (resolution?.trim()) act(() => postJson(`/admin/kb/flags/${flag.flag_id}/resolve`, { action, resolution: resolution.trim() }));
  }

  if (!proposal) {
    return (
      <div className="stack">
        <p className="small"><Link href={back}>← Back</Link></p>
        {error ? <div className="notice error" role="alert">{error}</div> : <PageSkeleton />}
      </div>
    );
  }
  const open = OPEN.includes(proposal.status);
  return (
    <div className="stack">
      <div>
        <p className="small" style={{ margin: 0 }}><Link href={back}>← Back</Link></p>
        <PageHead icon={<IconKnowledge size={26} />} title={proposal.title} subtitle={
          <div className="row">
            <ProposalStatus status={proposal.status} />
            <span className="pill neutral">{KB_ACTION[proposal.action]} · {KB_KIND[proposal.kind]}</span>
            {proposal.target_key && <span className="mono small">{proposal.target_key}</span>}
            <span className="muted small">
              {formatTime(proposal.created_at)}
              {proposal.proposer_name && ` · ${proposal.proposer_name}, ${proposal.organisation_name}`}
              {proposal.peer_outcome && ` · ${PEER_OUTCOME[proposal.peer_outcome]}`}
            </span>
          </div>
        } />
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      {notice && <div className="notice info" role="status">{notice}</div>}
      {proposal.decision_reason && <div className="notice info"><strong>Administrator:</strong> {proposal.decision_reason}</div>}
      {!admin && proposal.warnings.length > 0 && open && <div className="notice warn"><ul>{proposal.warnings.map((w) => <li key={w}>{w}</li>)}</ul></div>}

      <section className="card flush table-scroll" aria-label="Suggested entry">
        <div className="card-head">
          <h2 style={{ margin: 0 }}>{proposal.action === "retire" ? "Entry to remove" : proposal.action === "change" ? "Suggested correction" : "Suggested entry"}</h2>
        </div>
        {proposal.action === "retire"
          ? (proposal.current ? <EntryFields body={proposal.current} /> : <p className="card-body muted">The entry is no longer live.</p>)
          : <EntryFields body={proposal.body} before={proposal.action === "change" && open ? proposal.current : null} />}
      </section>
      {proposal.admin_edits && (
        <div className="notice info"><strong>Changed by the administrator before approval:</strong>
          <ul>{Object.entries(proposal.admin_edits).map(([k, [from, to]]) => <li key={k}>{k.replace(/_/g, " ")}: {String(from ?? "—")} → {String(to ?? "—")}</li>)}</ul>
        </div>
      )}

      <section className="card">
        <h2 style={{ marginTop: 0 }}>Why it was suggested</h2>
        <p>{proposal.rationale}</p>
        {proposal.references.length > 0 && (
          <ul>{proposal.references.map((r) => <li key={r}>{/^https?:\/\//i.test(r) ? <a href={r} target="_blank" rel="noreferrer noopener">{r}</a> : r}</li>)}</ul>
        )}
      </section>

      <section className="card">
        <h2 style={{ marginTop: 0 }}>Evidence check</h2>
        <KbEvidence check={proposal.ai_check} verdictHidden={!proposal.revealed && !!proposal.ai_check} />
      </section>

      {proposal.can_review && <ReviewForm id={id} onDone={load} />}

      <section className="card">
        <h2 style={{ marginTop: 0 }}>Peer reviews ({proposal.review_count})</h2>
        {!proposal.revealed && proposal.review_count > 0 && <p className="muted">Shown after you give yours, or when peer review closes.</p>}
        {proposal.review_count === 0 && <p className="muted">None yet.</p>}
        <ul className="erx-lines">
          {proposal.reviews.map((r, i) => (
            <li key={i}>
              <span className={`pill ${VERDICT[r.verdict][0]}`}>{VERDICT[r.verdict][1]}</span> {r.reviewer_name}, {r.organisation_name}{r.mine && " (you)"}
              {r.comment && <div>{r.comment}</div>}
              <div className="muted small">{formatTime(r.created_at)}</div>
            </li>
          ))}
        </ul>
      </section>

      {proposal.flags.length > 0 && (
        <section className="card">
          <h2 style={{ marginTop: 0 }}>Flags on this suggestion</h2>
          <ul className="erx-lines">
            {proposal.flags.map((f) => (
              <li key={f.flag_id}>
                <FlagText flag={f} />
                {admin && <div className="row"><button type="button" className="tiny" onClick={() => closeFlag(f, "resolve")}>Mark resolved</button><button type="button" className="tiny" onClick={() => closeFlag(f, "dismiss")}>Dismiss</button></div>}
              </li>
            ))}
          </ul>
        </section>
      )}

      {admin && open && <DecisionForm key={proposal.status} proposal={proposal} onDone={(message) => { setNotice(message); load(); }} />}

      {!admin && (
        <div className="row">
          {open && <FlagButton target={{ target_type: "proposal", proposal_id: id }} onRaised={load} />}
          {doctor && proposal.can_withdraw && (
            <button type="button" className="tiny" onClick={() => { if (window.confirm("Withdraw this suggestion?")) act(() => postJson(`/kb/proposals/${id}/withdraw`, {})); }}>Withdraw</button>
          )}
          {doctor && proposal.mine && proposal.status === "returned" && <Link className="button primary" href={`/kb/suggest?from=${id}`}>Revise and send again</Link>}
        </div>
      )}
    </div>
  );
}
