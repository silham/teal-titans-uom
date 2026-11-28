"use client";

import { useState } from "react";
import KbEntryForm from "@/components/KbEntryForm";
import { PreviewView } from "@/components/KbBits";
import { ApiError, api, postJson } from "@/lib/api";
import type { KbAction, KbBody, KbKind, KbOptions, KbPreview } from "@/lib/types";

/** An administrator's own change: add, correct or remove an entry. It goes live when saved. */
export default function KbDirectForm({ kind, action, entryKey, initial, options, flagId, onSaved, onCancel }: {
  kind: KbKind; action: KbAction; entryKey?: string; initial: KbBody; options: KbOptions | null; flagId?: string | null;
  onSaved: (result: { key: string; kb_version: string }) => void; onCancel?: () => void;
}) {
  const [body, setBody] = useState<KbBody>(initial);
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState<KbPreview | null>(null);
  const [seen, setSeen] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  const change = (next: KbBody) => { setBody(next); setPreview(null); setSeen(false); };
  const sent = action === "retire" ? null : body;

  async function check() {
    return postJson<KbPreview>("/admin/kb/preview", { kind, action, target_key: entryKey ?? null, body: sent });
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      // The first press shows what the change does; the second one saves it.
      if (!preview) { setPreview(await check()); return; }
      const common = { reason: reason.trim(), impact_acknowledged: seen, flag_id: flagId ?? null };
      const path = `/admin/kb/entries/${kind}/${encodeURIComponent(entryKey ?? "")}`;
      const result = action === "add"
        ? await postJson<{ key: string; kb_version: string }>("/admin/kb/entries", { ...common, kind, body: sent })
        : action === "retire"
          ? await postJson<{ key: string; kb_version: string }>(`${path}/retire`, common)
          : await api<{ key: string; kb_version: string }>(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...common, body: sent }) });
      onSaved(result);
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "Could not reach the server."));
      if (err instanceof ApiError && err.status === 409) setPreview(await check().catch(() => null));
    } finally {
      setBusy(false);
    }
  }

  const needsSeen = !!preview?.impact?.changed_cases.length;
  return (
    <form className="stack" onSubmit={submit}>
      {action !== "retire" && <KbEntryForm kind={kind} value={body} onChange={change} options={options} lockName={action === "change"} />}
      <div>
        <label htmlFor="kb-reason">Reason (kept in the audit log)</label>
        <input id="kb-reason" type="text" value={reason} required minLength={5} maxLength={500} onChange={(e) => setReason(e.target.value)} />
      </div>
      {preview && <PreviewView preview={preview} />}
      {needsSeen && (
        <label className="choice"><input type="checkbox" checked={seen} onChange={(e) => setSeen(e.target.checked)} /> I have seen how screening results change.</label>
      )}
      {error && <div className="notice error" role="alert">{error.message}{error.problems.length > 0 && <ul>{error.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</div>}
      <div className="row">
        <button type="submit" className={preview ? (action === "retire" ? "danger" : "primary") : ""}
          disabled={busy || reason.trim().length < 5 || (!!preview && (!preview.ok || (needsSeen && !seen)))}>
          {!preview ? "Check the change" : action === "retire" ? "Remove from screening" : "Save and make live"}
        </button>
        {onCancel && <button type="button" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}
