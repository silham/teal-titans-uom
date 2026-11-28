// Read-only pieces shared by the knowledge-base screens.
import { FIELD_LABEL, FLAG_CATEGORY, KB_STATUS } from "@/lib/kb";
import { formatTime } from "@/lib/api";
import type { KbBody, KbFlag, KbImpact, KbPreview, KbStatus } from "@/lib/types";

export function ProposalStatus({ status }: { status: KbStatus }) {
  const { label, pill } = KB_STATUS[status];
  return <span className={`pill ${pill}`}>{label}</span>;
}

export function OriginPill({ origin }: { origin: "curated" | "community" | "admin" }) {
  if (origin === "curated") return <span className="pill neutral">Curated</span>;
  return <span className="pill review">{origin === "community" ? "Community" : "Added by administrator"}</span>;
}

function show(value: unknown): string {
  if (Array.isArray(value)) return value.join(", ");
  if (value === null || value === undefined) return "";
  return String(value).replace(/_/g, " ");
}

/** An entry's fields. With `before`, changed fields show the old value too. */
export function EntryFields({ body, before }: { body: KbBody; before?: KbBody | null }) {
  const keys = Object.keys(FIELD_LABEL).filter((k) => show(body[k]) || (before && show(before[k])));
  return (
    <table>
      <tbody>
        {keys.map((key) => {
          const changed = before && show(before[key]) !== show(body[key]);
          const raw = key === "name" || key === "source";
          const text = (value: unknown) => (raw && typeof value === "string" ? value : show(value)) || "—";
          return (
            <tr key={key} className={changed ? "has-problem" : undefined}>
              <th scope="row" style={{ width: "13rem" }}>{FIELD_LABEL[key]}</th>
              <td>
                {text(body[key])}
                {changed && <div className="muted small">Was: {text(before![key])}</div>}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function ImpactView({ impact }: { impact: KbImpact | null | undefined }) {
  if (!impact) return null;
  if (!impact.available) return <div className="notice warn">The screening cases could not be run here, so the effect is unknown.</div>;
  if (impact.changed_cases.length === 0) {
    return <div className="notice info">None of the {impact.cases_run} screening test cases changes.</div>;
  }
  return (
    <div className="notice warn">
      <strong>{impact.changed_cases.length} of {impact.cases_run} screening test cases would change:</strong>
      <ul>
        {impact.changed_cases.map((c) => (
          <li key={c.case_id}>
            <span className="mono">{c.case_id}</span>: {c.before.replace(/_/g, " ")} → {c.after.replace(/_/g, " ")}
            {c.removed.map((line) => <div key={`r${line}`} className="small">No longer reported: {line}</div>)}
            {c.added.map((line) => <div key={`a${line}`} className="small">Newly reported: {line}</div>)}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function PreviewView({ preview }: { preview: KbPreview }) {
  return (
    <div className="stack">
      {!preview.ok && (
        <div className="notice error" role="alert">
          <strong>This cannot be used as it is:</strong>
          <ul>{preview.problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
      {preview.warnings.length > 0 && (
        <div className="notice warn"><strong>Please check:</strong><ul>{preview.warnings.map((w) => <li key={w}>{w}</li>)}</ul></div>
      )}
      <ImpactView impact={preview.impact} />
    </div>
  );
}

export function FlagText({ flag }: { flag: KbFlag }) {
  return (
    <div>
      <div className="row" style={{ gap: "0.4rem" }}>
        <span className={`pill ${flag.category === "unsafe" ? "major" : "moderate"}`}>{FLAG_CATEGORY[flag.category] ?? flag.category}</span>
        {flag.high_priority && <span className="pill contraindicated">Flagged by several organisations</span>}
        {flag.automatic && <span className="pill neutral">Raised by the AI check</span>}
      </div>
      <div>{flag.note}</div>
      <div className="muted small">
        {[flag.raised_by_name, flag.organisation_name, formatTime(flag.raised_at)].filter(Boolean).join(" · ")}
        {flag.resolution && <> · {flag.status}: {flag.resolution}</>}
      </div>
    </div>
  );
}
