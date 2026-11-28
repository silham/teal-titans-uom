// Words and small helpers for the knowledge-base screens.
import type { KbAnyKind, KbBody, KbKind, KbStatus, User } from "./types";

export const KB_KIND: Record<KbAnyKind, string> = {
  drug: "Medicine", allergy_class: "Allergy class", interaction: "Interaction", duplicate: "Duplicate rule",
};

export const KB_ACTION = { add: "New entry", change: "Correction", retire: "Removal" } as const;

export const KB_STATUS: Record<KbStatus, { label: string; pill: string }> = {
  peer_review: { label: "In peer review", pill: "busy" },
  awaiting_admin: { label: "Waiting for the administrator", pill: "moderate" },
  peer_declined: { label: "Declined by reviewers", pill: "major" },
  approved: { label: "Approved", pill: "ok" },
  rejected: { label: "Not accepted", pill: "neutral" },
  returned: { label: "Returned for changes", pill: "review" },
  withdrawn: { label: "Withdrawn", pill: "neutral" },
};

export const PEER_OUTCOME = {
  agreed: "Reviewers agreed", declined: "Reviewers disagreed", incomplete: "Peer review incomplete",
  no_reviewers: "No other doctor was available to review",
} as const;

export const FLAG_CATEGORY: Record<string, string> = {
  unsafe: "Unsafe", incorrect: "Incorrect", incomplete: "Incomplete", outdated: "Out of date",
  duplicate: "Duplicate entry", other: "Something else",
};

export const AI_VERDICT: Record<string, { label: string; pill: string }> = {
  supported: { label: "Supported by sources", pill: "ok" },
  partly_supported: { label: "Partly supported", pill: "moderate" },
  not_supported: { label: "Not supported", pill: "major" },
  insufficient_evidence: { label: "Not enough evidence", pill: "review" },
};

// The order here is the order an entry's fields are shown in.
export const FIELD_LABEL: Record<string, string> = {
  brand_names: "Product names", active_ingredients: "Active ingredients", strength: "Strength", form: "Form",
  rxcui: "RxNorm ID", drug_class: "Drug class", duplicate_groups: "Duplicate groups",
  name: "Class name", trigger_ingredients: "Medicines in the class", cross_reactive_ingredients: "May cross-react",
  aliases: "Other spellings", trigger_disposition: "Result (in class)", trigger_severity: "Severity (in class)",
  cross_disposition: "Result (cross-reactive)", cross_severity: "Severity (cross-reactive)",
  cross_reactivity_notes: "Cross-reactivity notes",
  drug_a: "First ingredient", drug_b: "Second ingredient", severity: "Severity", mechanism_effect: "What happens",
  label: "Group", members: "Products covered", risk: "Risk",
  recommended_action: "What to do", source: "Evidence source",
};

export function emptyBody(kind: KbKind): KbBody {
  if (kind === "drug") {
    return { brand_names: [], active_ingredients: "", strength: "", form: "tablet", rxcui: "", drug_class: "", source: "", duplicate_groups: [] };
  }
  if (kind === "allergy_class") {
    return {
      name: "", trigger_ingredients: [], cross_reactive_ingredients: [], cross_reactivity_notes: "", recommended_action: "",
      source: "", aliases: [], trigger_severity: "major", trigger_disposition: "alert", cross_severity: null, cross_disposition: null,
    };
  }
  return { drug_a: "", drug_b: "", severity: "major", mechanism_effect: "", recommended_action: "", source: "" };
}

/** A verified doctor or pharmacist: may read the knowledge base and flag problems. */
export function isClinician(user: User): boolean {
  return user.kind === "professional" && user.organisation?.status === "verified"
    && ["doctor", "pharmacist"].some((r) => user.roles.includes(r) && (user.verified_licences ?? []).includes(r));
}

export function isLicensedDoctor(user: User): boolean {
  return isClinician(user) && user.roles.includes("doctor") && (user.verified_licences ?? []).includes("doctor");
}

/** The knowledge-base entry a finding's rule reference points at, if it is one that can be flagged. */
export function ruleTarget(ref: string): { kind: KbAnyKind; key: string } | null {
  if (/^C?I\d+$/.test(ref)) return { kind: "interaction", key: ref };
  if (/^DUP(?!90)\d{3}$/.test(ref)) return { kind: "duplicate", key: ref };
  if (/^[a-z][a-z0-9_]+$/.test(ref)) return { kind: "allergy_class", key: ref };
  return null;
}
