"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { EntryFields, ImpactView } from "@/components/KbBits";
import PageHead, { Stat } from "@/components/PageHead";
import Shell from "@/components/Shell";
import { SkeletonCard, SkeletonStatGrid } from "@/components/Skeleton";
import { IconCheck, IconClose, IconUpload } from "@/components/icons";
import { ApiError, postForm } from "@/lib/api";
import { KB_KIND } from "@/lib/kb";
import type { KbImportCounts, KbImportPreview, KbKind } from "@/lib/types";

const ZONES: { kind: KbKind; field: string; title: string; hint: string }[] = [
  { kind: "drug", field: "drugs", title: "Medicines", hint: "One product per row: names, ingredients, strength and form." },
  { kind: "allergy_class", field: "allergy_classes", title: "Allergy classes", hint: "One class per row, with the medicines in it and those that may cross-react." },
  { kind: "interaction", field: "interactions", title: "Interactions", hint: "One pair of ingredients per row, with severity, effect and what to do." },
];
type Files = Partial<Record<KbKind, File>>;
type Done = { import_id: string; counts: KbImportCounts; kb_version: string };

const size = (bytes: number) => (bytes < 1024 ? `${bytes} bytes` : `${Math.ceil(bytes / 1024)} KB`);
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function DropZone({ zone, file, rows, onFile }: {
  zone: (typeof ZONES)[number]; file?: File; rows?: number; onFile: (file: File | undefined) => void;
}) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const id = `file-${zone.kind}`;
  return (
    <div className={`drop-zone ${over ? "over" : ""} ${file ? "filled" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); const dropped = e.dataTransfer.files[0]; if (dropped) onFile(dropped); }}>
      <h3>{zone.title}</h3>
      <p className="muted small">{zone.hint}</p>
      {file ? (
        <div className="drop-file">
          <span>
            <strong>{file.name}</strong>
            <span className="muted small"> · {rows === undefined ? size(file.size) : plural(rows, "row")}</span>
          </span>
          <button type="button" className="icon-btn" aria-label={`Remove ${file.name}`}
            onClick={() => { if (input.current) input.current.value = ""; onFile(undefined); }}><IconClose size={16} /></button>
        </div>
      ) : (
        <button type="button" onClick={() => input.current?.click()}><IconUpload size={16} /> Choose or drop a CSV file</button>
      )}
      <input ref={input} id={id} type="file" accept=".csv,text/csv" hidden aria-label={`${zone.title} CSV file`}
        onChange={(e) => onFile(e.target.files?.[0])} />
      <a className="small" href={`/api/admin/kb/import/templates/${zone.kind}.csv`} download>Download template</a>
    </div>
  );
}

function Review({ preview }: { preview: KbImportPreview }) {
  return (
    <>
      <div className="stat-row">
        <Stat value={preview.counts.add} label="To add" />
        <Stat value={preview.counts.replace} label="To replace" />
        <Stat value={preview.counts.unchanged} label="Already live" />
        <Stat value={preview.error_count} label="Errors" />
      </div>

      {preview.error_count > 0 && (
        <section className="card flush" aria-labelledby="errors-title">
          <div className="card-head">
            <h2 id="errors-title" style={{ margin: 0 }}>Fix these, then check the files again</h2>
            <div className="muted small">Nothing is imported while any row has a problem.</div>
          </div>
          <div className="table-scroll"><table>
            <thead><tr><th>File</th><th>Line</th><th>Column</th><th>Problem</th></tr></thead>
            <tbody>
              {preview.errors.map((e, i) => (
                <tr key={i}>
                  <td className="small">{e.file}</td><td className="small">{e.line ?? "—"}</td>
                  <td className="mono small">{e.column ?? "—"}</td><td>{e.message}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
          {preview.error_count > preview.errors.length && (
            <p className="muted small card-body">Showing the first {preview.errors.length} of {preview.error_count}.</p>
          )}
        </section>
      )}

      {preview.warnings.length > 0 && (
        <div className="notice warn"><strong>Please check:</strong><ul>{preview.warnings.map((w) => <li key={w}>{w}</li>)}</ul></div>
      )}
      <ImpactView impact={preview.impact} />

      {ZONES.map(({ kind, title }) => {
        const rows = preview.rows.filter((r) => r.kind === kind);
        if (rows.length === 0) return null;
        return (
          <section className="card" key={kind}>
            <details>
              <summary>{title}: {plural(rows.length, "change")}</summary>
              <ul className="erx-lines">
                {rows.map((r) => (
                  <li key={`${r.file}:${r.line}`}>
                    <details className="import-row">
                      <summary>
                        <span className={`pill ${r.action === "add" ? "ok" : "moderate"}`}>{r.action === "add" ? "Add" : "Replace"}</span>{" "}
                        {r.title} {r.key && <span className="mono small muted">{r.key}</span>}
                        <span className="muted small"> · line {r.line}</span>
                      </summary>
                      <div className="table-scroll"><EntryFields body={r.after} before={r.before} /></div>
                    </details>
                  </li>
                ))}
              </ul>
            </details>
          </section>
        );
      })}
      {preview.rows_not_listed > 0 && <p className="muted small">{preview.rows_not_listed} more changes are counted above but not listed.</p>}
    </>
  );
}

function BulkImport() {
  const [files, setFiles] = useState<Files>({});
  const [preview, setPreview] = useState<KbImportPreview | null>(null);
  const [reason, setReason] = useState("");
  const [seen, setSeen] = useState(false);
  const [busy, setBusy] = useState<"checking" | "applying" | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [done, setDone] = useState<Done | null>(null);

  const chosen = Object.keys(files).length > 0;
  const changes = preview ? preview.counts.add + preview.counts.replace : 0;
  const mustAcknowledge = Boolean(preview?.impact?.changed_cases.length);

  function setFile(kind: KbKind, file: File | undefined) {
    setFiles((current) => {
      const next = { ...current };
      if (file) next[kind] = file; else delete next[kind];
      return next;
    });
    setPreview(null);
    setSeen(false);
    setError(null);
  }

  function form(): FormData {
    const data = new FormData();
    for (const { kind, field } of ZONES) { const file = files[kind]; if (file) data.set(field, file); }
    return data;
  }

  function fail(err: unknown) {
    setError(err instanceof ApiError ? err : new ApiError(0, "Could not reach the server."));
  }

  async function check() {
    setBusy("checking");
    setError(null);
    setPreview(null);
    setSeen(false);
    try {
      setPreview(await postForm<KbImportPreview>("/admin/kb/import/preview", form()));
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  }

  async function apply(event: React.FormEvent) {
    event.preventDefault();
    if (!preview) return;
    setBusy("applying");
    setError(null);
    const data = form();
    data.set("reason", reason.trim());
    data.set("kb_version", preview.kb_version);
    data.set("impact_acknowledged", String(seen));
    try {
      setDone(await postForm<Done>("/admin/kb/import", data));
    } catch (err) {
      fail(err);
      // The preview no longer describes what would happen.
      if (err instanceof ApiError && err.status === 409) setPreview(null);
    } finally {
      setBusy(null);
    }
  }

  function startAgain() {
    setFiles({});
    setPreview(null);
    setReason("");
    setSeen(false);
    setDone(null);
  }

  return (
    <div className="stack">
      <div>
        <p className="small" style={{ margin: 0 }}><Link href="/admin/kb">← Knowledge base</Link></p>
        <PageHead icon={<IconUpload size={26} />} title="Bulk import"
          subtitle="Load medicines, allergy classes and interactions from CSV files. Every row is checked first; then all of them go into screening together, without peer review." />
      </div>

      {done ? (
        <section className="card stack" role="status">
          <div className="row"><span className="pill ok"><IconCheck size={14} /> Imported</span><span className="mono small">{done.import_id}</span></div>
          <p style={{ margin: 0 }}>
            Added {done.counts.add} {done.counts.add === 1 ? "entry" : "entries"}, replaced {done.counts.replace} and left {done.counts.unchanged} as they were.
            Screening now uses rules version <span className="mono">{done.kb_version}</span>. The AI check runs on the new entries over the coming hours and flags any the sources do not support.
          </p>
          <div className="row">
            <Link className="button primary" href="/admin/kb?tab=entries&origin=admin">See the entries</Link>
            <button type="button" onClick={startAgain}>Import more</button>
          </div>
        </section>
      ) : (
        <>
          <section className="stack" aria-label="Files">
            <div className="drop-grid">
              {ZONES.map((zone) => (
                <DropZone key={zone.kind} zone={zone} file={files[zone.kind]}
                  rows={preview?.files.find((f) => f.kind === zone.kind)?.rows}
                  onFile={(file) => setFile(zone.kind, file)} />
              ))}
            </div>
            <p className="muted small" style={{ marginBottom: 0 }}>
              Use one, two or all three files. An interaction or allergy class may name an ingredient whose medicine is in the same import.
              A row with the ID of an entry, or describing one that exists, replaces it; nothing is removed. Separate several values in one cell with “;”.
            </p>
            <div>
              <button type="button" className="primary" disabled={!chosen || busy !== null} onClick={check}>
                {busy === "checking" ? "Checking…" : "Check the files"}
              </button>
            </div>
          </section>

          {error && (
            <div className="notice error" role="alert">
              {error.message}
              {error.problems.length > 0 && <ul>{error.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
            </div>
          )}

          {busy === "checking" && <><SkeletonStatGrid n={4} /><SkeletonCard lines={5} /></>}

          {preview && <Review preview={preview} />}

          {preview?.ok && changes === 0 && <div className="notice info">Every row is already live. There is nothing to import.</div>}
          {preview?.ok && changes > 0 && (
            <form className="card stack" onSubmit={apply}>
              <h2 style={{ margin: 0 }}>Apply</h2>
              <div>
                <label htmlFor="reason">Why are you importing these?</label>
                <input id="reason" type="text" required minLength={5} maxLength={500} value={reason}
                  placeholder="For example: national formulary, 2026 edition" onChange={(e) => setReason(e.target.value)} />
              </div>
              {mustAcknowledge && (
                <label className="choice">
                  <input type="checkbox" checked={seen} onChange={(e) => setSeen(e.target.checked)} />
                  I have reviewed the screening impact above
                </label>
              )}
              <div>
                <button type="submit" className="primary" disabled={busy !== null || reason.trim().length < 5 || (mustAcknowledge && !seen)}>
                  {busy === "applying" ? "Importing…" : `Apply import (${changes} ${changes === 1 ? "change" : "changes"})`}
                </button>
              </div>
            </form>
          )}
        </>
      )}
    </div>
  );
}

export default function Page() {
  return <Shell area="admin"><BulkImport /></Shell>;
}
