/** Names for consent scopes, as shown to pharmacies, clinics and patients. */
export const SCOPE_LABEL: Record<string, string> = {
  allergies: "Allergies", active_medications: "Current medicines", history: "Medical history",
  vitals: "Weight, height, blood type", past_prescriptions: "Past prescriptions",
};

/** An e-prescription's state, and the badge it gets. */
export const ERX_STATE: Record<string, { label: string; pill: string }> = {
  issued: { label: "Ready to fill", pill: "busy" },
  filled: { label: "Filled", pill: "ok" },
  cancelled: { label: "Cancelled", pill: "neutral" },
  expired: { label: "Expired", pill: "neutral" },
};

/** What a pharmacist did with an e-prescription, as told to the doctor. */
export const ERX_ACTION: Record<string, string> = {
  approve: "Dispensed",
  override: "Dispensed after overriding an alert",
  escalate: "Referred back to you",
};

export const FINDING_TYPE: Record<string, string> = {
  allergy: "Allergy", contraindication: "Condition caution", interaction: "Interaction", dose: "Dose check",
  duplicate: "Duplicate therapy", missing_context: "Missing information",
};

/** One line of a prescription as a sentence: "Amoxil 500 mg capsule — 1, TDS, for 5 days". */
export function erxLineText(line: { drug_name: string; strength?: string | null; form?: string | null; dose?: string | null;
  frequency?: string | null; duration?: string | null; as_needed?: boolean }): string {
  const title = [line.drug_name, line.strength, line.form].filter(Boolean).join(" ");
  const directions = [line.dose, line.frequency, line.as_needed ? "when needed" : null, line.duration && `for ${line.duration}`]
    .filter(Boolean).join(", ");
  return directions ? `${title} — ${directions}` : title;
}
