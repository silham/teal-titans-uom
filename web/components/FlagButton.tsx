"use client";

import { useState } from "react";
import { ApiError, postJson } from "@/lib/api";
import { FLAG_CATEGORY } from "@/lib/kb";
import type { KbAnyKind } from "@/lib/types";

export type FlagTarget =
  | { target_type: "entry"; kind: KbAnyKind; key: string }
  | { target_type: "proposal"; proposal_id: string };

/** "Report a problem" for an entry or a suggestion. A flag never changes screening; an administrator decides. */
export default function FlagButton({ target, label = "Flag a problem", onRaised }: {
  target: FlagTarget; label?: string; onRaised?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [category, setCategory] = useState("incorrect");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await postJson("/kb/flags", { ...target, category, note: note.trim() });
      setDone(true);
      setOpen(false);
      onRaised?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  if (done) return <span className="muted small" role="status">Flagged. An administrator will review it.</span>;
  if (!open) return <button type="button" className="tiny" onClick={() => setOpen(true)}>{label}</button>;
  const id = target.target_type === "entry" ? `${target.kind}-${target.key}` : target.proposal_id;
  return (
    <form className="stack" onSubmit={submit} style={{ width: "100%", maxWidth: "34rem" }}>
      <div>
        <label htmlFor={`flag-category-${id}`}>What is wrong?</label>
        <select id={`flag-category-${id}`} value={category} onChange={(e) => setCategory(e.target.value)}>
          {Object.entries(FLAG_CATEGORY).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </select>
      </div>
      <div>
        <label htmlFor={`flag-note-${id}`}>Details (no patient names or numbers)</label>
        <textarea id={`flag-note-${id}`} value={note} required minLength={5} maxLength={1000} onChange={(e) => setNote(e.target.value)} />
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="row">
        <button type="submit" className="primary tiny" disabled={busy || note.trim().length < 5}>Send flag</button>
        <button type="button" className="tiny" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}
