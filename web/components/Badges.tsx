import type { Finding, Status } from "@/lib/types";

// Severity is never shown by colour alone: every badge carries an icon and a word.
const ICONS = {
  contraindicated: (
    <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden><polygon points="4,0.5 10,0.5 13.5,4 13.5,10 10,13.5 4,13.5 0.5,10 0.5,4" fill="currentColor" /><rect x="3" y="6" width="8" height="2" fill="#8f1220" /></svg>
  ),
  major: (
    <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden><path d="M7 1 13.5 12.5H0.5Z" fill="currentColor" /><rect x="6.3" y="5" width="1.4" height="4" fill="#fff" /><rect x="6.3" y="10" width="1.4" height="1.4" fill="#fff" /></svg>
  ),
  moderate: (
    <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden><circle cx="7" cy="7" r="6.2" fill="currentColor" /><rect x="6.3" y="3.4" width="1.4" height="4.6" fill="#fff" /><rect x="6.3" y="9.3" width="1.4" height="1.4" fill="#fff" /></svg>
  ),
  review: (
    <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden><circle cx="7" cy="7" r="5.6" fill="none" stroke="currentColor" strokeWidth="1.4" strokeDasharray="2.4 1.6" /><text x="7" y="10.2" textAnchor="middle" fontSize="8.5" fontWeight="700" fill="currentColor">?</text></svg>
  ),
  ok: (
    <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden><path d="M2 7.5 5.5 11 12 3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
  ),
};

export function severityKey(finding: Pick<Finding, "disposition" | "severity">): "contraindicated" | "major" | "moderate" | "review" {
  if (finding.disposition !== "alert" || !finding.severity) return "review";
  return finding.severity;
}

const SEVERITY_WORD = { contraindicated: "Contraindicated", major: "Major", moderate: "Moderate", review: "Requires review" };

export function SeverityBadge({ finding }: { finding: Pick<Finding, "disposition" | "severity"> }) {
  const key = severityKey(finding);
  return <span className={`pill ${key}`}>{ICONS[key]}{SEVERITY_WORD[key]}</span>;
}

export function OutcomeBadge({ outcome, rank }: { outcome: string | null; rank?: number | null }) {
  if (!outcome) return <span className="muted">—</span>;
  if (outcome === "no_alert") return <span className="pill ok">{ICONS.ok}No alerts</span>;
  if (outcome === "requires_review") return <span className="pill review">{ICONS.review}Requires review</span>;
  const key = rank === 3 ? "contraindicated" : rank === 2 ? "major" : "moderate";
  return <span className={`pill ${key}`}>{ICONS[key]}{SEVERITY_WORD[key]} alert</span>;
}

const STATUS: Record<Status, { label: string; tone: string }> = {
  processing: { label: "Reading", tone: "busy" },
  awaiting_confirmation: { label: "Needs staff confirmation", tone: "moderate" },
  screening: { label: "Screening", tone: "busy" },
  awaiting_decision: { label: "Needs pharmacist decision", tone: "major" },
  approved: { label: "Approved", tone: "ok" },
  approved_with_override: { label: "Approved with override", tone: "ok" },
  escalated: { label: "Escalated to prescriber", tone: "review" },
  failed: { label: "Failed", tone: "contraindicated" },
};

export function StatusPill({ status }: { status: Status }) {
  const { label, tone } = STATUS[status] ?? { label: status, tone: "neutral" };
  return (
    <span className={`pill ${tone}`}>
      {tone === "busy" && <span className="spinner" aria-hidden style={{ width: 10, height: 10 }} />}
      {label}
    </span>
  );
}

export const STATUS_LABEL = Object.fromEntries(Object.entries(STATUS).map(([k, v]) => [k, v.label])) as Record<Status, string>;
