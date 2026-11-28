import { formatTime } from "@/lib/api";
import { AI_VERDICT } from "@/lib/kb";
import type { KbCheck } from "@/lib/types";

const CHECK_PILL = { pass: ["ok", "Pass"], fail: ["major", "Fail"], unknown: ["neutral", "Unknown"] } as const;
const CLAIM_WORD = { supported: "Supported", contradicted: "Contradicted", not_found: "Not addressed" } as const;

/** What the public sources say and, once visible to this reader, what the AI made of them. Advice only. */
export default function KbEvidence({ check, verdictHidden }: { check: KbCheck | null | undefined; verdictHidden?: boolean }) {
  if (!check) {
    return <p className="muted row"><span className="spinner" aria-hidden /> Gathering evidence. Refresh in a moment.</p>;
  }
  const sources = check.sources ?? [];
  const title = (ref: string | null) => sources.find((s) => s.ref === ref);
  const verdict = check.verdict ? AI_VERDICT[check.verdict] : null;
  return (
    <div className="stack">
      {check.status === "failed" && <div className="notice warn">{check.error} It will be tried again.</div>}
      {check.status === "off" && <div className="notice info">The AI check is turned off. The source checks below still ran.</div>}
      {verdictHidden && <div className="notice info">The AI&apos;s opinion is shown after you give your own review, or when peer review closes.</div>}
      {verdict && (
        <div>
          <div className="row">
            <span className={`pill ${verdict.pill}`}>{verdict.label}</span>
            <span className="muted small">
              AI advice only · confidence {check.confidence} of 5 · {check.provider}{check.model ? ` ${check.model}` : ""} · {formatTime(check.at)}
            </span>
          </div>
          <p>{check.summary}</p>
          {check.claims && check.claims.length > 0 && (
            <ul className="erx-lines">
              {check.claims.map((c, i) => (
                <li key={i}>
                  <strong>{CLAIM_WORD[c.verdict]}:</strong> {c.claim}
                  {c.cited && c.quote ? (
                    <div className="small">
                      “{c.quote}” — <a href={title(c.source_ref)?.url} target="_blank" rel="noreferrer">{title(c.source_ref)?.title}</a>
                    </div>
                  ) : <div className="muted small">No checkable quotation.</div>}
                </li>
              ))}
            </ul>
          )}
          {!!check.concerns?.length && <div className="notice warn"><strong>Concerns</strong><ul>{check.concerns.map((c) => <li key={c}>{c}</li>)}</ul></div>}
          {!!check.suggested_changes?.length && <div className="notice info"><strong>Suggested changes</strong><ul>{check.suggested_changes.map((c) => <li key={c}>{c}</li>)}</ul></div>}
        </div>
      )}
      {!!check.checks?.length && (
        <ul className="erx-lines">
          {check.checks.map((c) => (
            <li key={c.check}>
              <span className={`pill ${CHECK_PILL[c.result][0]}`}>{CHECK_PILL[c.result][1]}</span> {c.check}
              <div className="muted small">{c.detail}</div>
            </li>
          ))}
        </ul>
      )}
      {sources.length > 0 ? (
        <div>
          <strong className="small">Sources</strong>
          {sources.map((s) => (
            <details key={s.ref}>
              <summary>{s.title}</summary>
              <p className="small">{s.text}</p>
              <p className="small"><a href={s.url} target="_blank" rel="noreferrer">Open at {s.source}</a>{s.effective ? ` · label date ${s.effective}` : ""}</p>
            </details>
          ))}
        </div>
      ) : <p className="muted small">No public source text was found.</p>}
    </div>
  );
}
