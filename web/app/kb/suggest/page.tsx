"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import KbEntryForm from "@/components/KbEntryForm";
import { EntryFields, PreviewView } from "@/components/KbBits";
import Shell, { useSession } from "@/components/Shell";
import { PageSkeleton } from "@/components/Skeleton";
import { ApiError, api, postJson } from "@/lib/api";
import { KB_KIND, emptyBody, isLicensedDoctor } from "@/lib/kb";
import type { KbAction, KbBody, KbEntryDetail, KbKind, KbOptions, KbPreview, KbProposal } from "@/lib/types";
import PageHead from "@/components/PageHead";
import { IconKnowledge } from "@/components/icons";

interface Start { kind: KbKind; action: KbAction; key: string | null; body: KbBody; rationale: string; references: string }

function Suggest() {
  const { user } = useSession();
  const router = useRouter();
  const [form, setForm] = useState<Start | null>(null);
  const [options, setOptions] = useState<KbOptions | null>(null);
  const [preview, setPreview] = useState<KbPreview | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  // ?kind=&key= corrects a live entry; ?from= revises a returned suggestion; neither starts a new entry.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const from = params.get("from");
    const kind = (params.get("kind") as KbKind) || "drug";
    const key = params.get("key");
    const blank: Start = { kind, action: "add", key: null, body: emptyBody(kind), rationale: "", references: "" };
    const load = async (): Promise<Start> => {
      if (from) {
        const p = await api<KbProposal>(`/kb/proposals/${from}`);
        return { kind: p.kind, action: p.action, key: p.action === "add" ? null : p.target_key, body: p.action === "retire" ? p.current ?? {} : p.body, rationale: p.rationale, references: p.references.join("\n") };
      }
      if (key) {
        const entry = await api<KbEntryDetail>(`/kb/entries/${kind}/${encodeURIComponent(key)}`);
        return { ...blank, action: "change", key, body: entry.body ?? emptyBody(kind) };
      }
      return blank;
    };
    load().then(setForm).catch((err) => { setError(err); setForm(blank); });
    api<KbOptions>("/kb/options").then(setOptions).catch(() => undefined);
  }, []);

  if (!isLicensedDoctor(user)) return <div className="notice warn">Only doctors with a verified registration can suggest entries. You can still flag a problem.</div>;
  if (!form) return <PageSkeleton cards={1} />;

  const update = (next: Partial<Start>) => { setForm({ ...form, ...next }); setPreview(null); };
  const change = {
    kind: form.kind, action: form.action, target_key: form.key,
    body: form.action === "retire" ? null : form.body,
  };

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "Could not reach the server."));
    } finally {
      setBusy(false);
    }
  }

  const check = () => run(async () => setPreview(await postJson<KbPreview>("/kb/proposals/preview", change)));
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    run(async () => {
      const made = await postJson<{ proposal_id: string }>("/kb/proposals", {
        ...change, rationale: form.rationale.trim(), references: form.references.split("\n").map((r) => r.trim()).filter(Boolean),
      });
      router.push(`/kb/proposals/${made.proposal_id}`);
    });
  };

  return (
    <form className="stack" onSubmit={submit}>
      <div>
        <p className="small" style={{ margin: 0 }}><Link href="/kb">← Knowledge base</Link></p>
        <PageHead icon={<IconKnowledge size={26} />} title={form.key ? `Suggest a change to ${form.key}` : "Suggest a new entry"}
          subtitle="Other doctors review it and an administrator decides. Nothing changes in screening until then. Never include patient names or numbers." />
      </div>
      <section className="card stack">
        {form.key ? (
          <fieldset>
            <legend>What should happen?</legend>
            <label className="choice"><input type="radio" name="action" checked={form.action === "change"} onChange={() => update({ action: "change" })} /> Correct it</label>
            <label className="choice"><input type="radio" name="action" checked={form.action === "retire"} onChange={() => update({ action: "retire" })} /> Remove it from screening</label>
          </fieldset>
        ) : (
          <div>
            <label htmlFor="suggest-kind">What are you adding?</label>
            <select id="suggest-kind" value={form.kind} style={{ maxWidth: "20rem" }}
              onChange={(e) => { const kind = e.target.value as KbKind; update({ kind, body: emptyBody(kind) }); }}>
              {(["drug", "allergy_class", "interaction"] as KbKind[]).map((k) => <option key={k} value={k}>{KB_KIND[k]}</option>)}
            </select>
          </div>
        )}
        {form.action === "retire"
          ? <EntryFields body={form.body} />
          : <KbEntryForm key={`${form.kind}:${form.key ?? "new"}`} kind={form.kind} value={form.body} options={options} lockName={form.action === "change"} onChange={(body) => update({ body })} />}
      </section>
      <section className="card stack">
        <div>
          <label htmlFor="rationale">Why? What have you seen or read?</label>
          <textarea id="rationale" required minLength={10} maxLength={2000} value={form.rationale} onChange={(e) => setForm({ ...form, rationale: e.target.value })} />
        </div>
        <div>
          <label htmlFor="references">References, one per line (up to five)</label>
          <textarea id="references" value={form.references} onChange={(e) => setForm({ ...form, references: e.target.value })} />
        </div>
      </section>
      {preview && <PreviewView preview={preview} />}
      {error && <div className="notice error" role="alert">{error.message}{error.problems.length > 0 && <ul>{error.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</div>}
      <div className="row">
        <button type="button" disabled={busy} onClick={check}>Check it</button>
        <button type="submit" className="primary" disabled={busy || form.rationale.trim().length < 10 || preview?.ok === false}>Send for review</button>
      </div>
    </form>
  );
}

export default function Page() {
  return <Shell><Suggest /></Shell>;
}
