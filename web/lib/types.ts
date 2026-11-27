// Mirrors the Pydantic contracts in project/pharmalens/contracts (see docs/DATA_CONTRACTS.md).

export type Role = "staff" | "pharmacist" | "doctor" | "owner" | "member" | "admin" | "patient";
export interface Organisation { organisation_id: string; name: string; kind: "pharmacy" | "clinic"; status: "pending" | "verified" | "rejected" | "suspended" }
export interface User {
  account_id: string; username: string; display_name: string; email: string;
  kind: "patient" | "professional" | "admin"; role: Role; roles: string[];
  organisation: Organisation | null; licence_verified: boolean; verified_licences?: string[]; patient_id: string | null;
  organisations?: { organisation_id: string; name: string; kind: string; roles: string[]; organisation_status: string }[];
}

export interface ExtractedField {
  value: string | boolean | null;
  raw_text: string | null;
  confidence: "high" | "medium" | "low";
  needs_review: boolean;
  review_reasons: string[];
}

export const ITEM_FIELDS = ["drug_name", "strength", "form", "dose", "frequency", "duration", "route", "timing"] as const;
export type ItemField = (typeof ITEM_FIELDS)[number];

export type ExtractedItem = { line_no: number; bbox: number[] | null; as_needed: ExtractedField } & Record<ItemField, ExtractedField>;

export interface Candidate { catalogue_id: string; label: string; score: number }
export interface Reconciled {
  item_id: string; name_as_read: string; catalogue_id: string | null; subject: string | null;
  match: "exact" | "fuzzy" | "unresolved"; candidates: Candidate[]; drug_class: string | null;
}

export interface Item {
  line_no: number;
  extracted: ExtractedItem;
  confirmed: ExtractedItem | null;
  reconciled: Reconciled | null;
  bbox: number[] | null;
}

export type Severity = "contraindicated" | "major" | "moderate" | null;
export interface Evidence { kind: "rule" | "prescription_line" | "patient_record"; ref: string; text: string; raw_text: string | null; bbox: number[] | null }
export interface Finding {
  finding_id: string; type: string; types: string[]; disposition: "alert" | "requires_review"; severity: Severity;
  rule_refs: string[]; subjects: string[]; item_ids: string[]; what: string; why: string; action: string;
  sources: string[]; evidence: Evidence[]; uncertainty: string[];
  resolution: "acknowledged" | "overridden" | "escalated" | null; override_reason: string | null; override_note: string | null;
}

export interface Allergy { substance: string; allergy_class?: string | null; reaction?: string | null }
export interface ActiveMedication { name: string; strength?: string | null; dose?: string | null; frequency?: string | null }
export interface Condition { name: string; note?: string | null }
export interface Patient {
  patient_id: string; name: string | null; age: number | null; sex: string | null;
  allergies: Allergy[] | null; active_medications: ActiveMedication[] | null;
  weight_kg?: number | null; height_cm?: number | null; blood_type?: string | null;
  conditions?: Condition[] | null;
  /** How the record was obtained for this review: under consent, refused (no consent), or no patient identified. */
  access?: "granted" | "no_consent" | "unidentified" | "paused"; scope?: string[];
  /** The record entries behind the lists above, with their source (see RecordEntries). */
  entries?: Entry[];
}

export type EntryKind = "allergy" | "medication" | "condition" | "vital" | "no_known_allergies" | "no_current_medications";
/** A record entry. Pharmacies and clinics see the kind of source only; the patient also sees names and history. */
export interface Entry {
  entry_id: string; kind: EntryKind; body: Record<string, string | number | undefined>;
  source: "patient" | "doctor" | "pharmacy" | "import";
  origin: "self_reported" | "counter_report" | "dispensed" | "clinician" | "imported";
  created_at: string; valid_until: string | null;
  // Pharmacy and clinic view
  own_organisation?: boolean; disputed?: boolean; dispute_note?: string | null;
  // Patient's own view
  status?: "active" | "ended" | "entered_in_error"; current?: boolean; own?: boolean;
  organisation_name?: string | null; author_name?: string | null; ended_at?: string | null;
  ended_by_role?: string | null; end_reason?: string | null; disputed_at?: string | null;
}
export interface DispensedItem {
  line_no: number; name: string | null; strength: string | null; dose: string | null; frequency: string | null;
  duration: string | null; ingredients: string | null;
}
export interface Dispense {
  dispense_id: string; created_at: string; items: DispensedItem[];
  organisation_name?: string | null; own_organisation?: boolean; decision?: string; added_to_record?: boolean;
}

export interface ConsentRequest {
  request_id: string; status: "pending" | "approved" | "denied" | "expired" | "locked" | "cancelled";
  purpose: "dispense" | "consult"; scope: string[]; duration_hours: number; expires_at: string;
  decided_via: string | null; code_attempts_left?: number; message?: string;
  grant?: { grant_id: string; expires_at: string; scope: string[] } | null;
  patient?: { patient_id: string; name: string } | null;
}

export type Status =
  | "processing" | "awaiting_confirmation" | "screening" | "awaiting_decision"
  | "approved" | "approved_with_override" | "escalated" | "failed";

export interface TraceStep { at: string; agent: string; tool: string; summary: string }

export interface Prescription {
  prescription_id: string; patient_id: string | null; patient_name: string | null; entry_mode: "image" | "typed"; status: Status;
  has_image: boolean; image_width: number | null; image_height: number | null; extractor: string | null;
  extraction: { unreadable_regions: string[]; image_quality: string | null; prescriber: ExtractedField; date: ExtractedField } | null;
  context_requests: { key: "allergies" | "active_medications"; question: string }[];
  confirmation_note: string | null; trace: TraceStep[]; outcome: "alert" | "requires_review" | "no_alert" | null;
  decision: { action: string; by: string; at: string; note: string | null } | null;
  kb_version: string | null; error: string | null; created_by: string; created_at: string; updated_at: string;
}

export interface Detail {
  prescription: Prescription; patient: Patient | null; items: Item[]; findings: Finding[];
  dispense?: Dispense | null;
  /** The e-prescription this review started from: who wrote it (never what screening found when it was written). */
  e_prescription?: ErxOrigin | null;
  can: { confirm: boolean; decide: boolean };
}

export interface QueueRow {
  prescription_id: string; patient_id: string | null; patient_name: string | null; entry_mode: string; status: Status;
  e_prescription_id?: string | null;
  outcome: string | null; created_by: string; created_at: string; item_count: number; alert_count: number;
  review_count: number; top_severity_rank: number | null; error: string | null;
}

export interface AuditRow {
  id: number; at: string; actor_id: string; actor_role: string; action: string; prescription_id: string | null;
  organisation_id?: string | null; patient_id?: string | null; consent_grant_id?: string | null;
  entity: string | null; before: Record<string, unknown> | null; after: Record<string, unknown> | null;
  reason_code: string | null; note: string | null;
}

export interface Meta {
  kb_version: string; extractor: string; extractor_is_external: boolean;
  override_reasons: Record<string, string>;
  rule_counts: { drugs: number; interactions: number; allergy_classes: number; duplicates: number };
  demo_organisation?: boolean;
}

/** A scan sent from a paired scanner phone. */
export interface Scan {
  scan_id: string; kind: "prescription_image" | "patient_code" | "e_prescription"; created_at: string; expires_at: string;
  quality: { sharpness?: number; glare?: number; brightness?: number; warnings?: string[] } | null;
  consent_request_id: string | null; e_prescription_id?: string | null; member_name?: string | null; has_image: boolean;
  /** Delivered to a page that closed without using it. */
  returned?: boolean;
  session_id?: string | null;
}
export interface CaptureSession {
  session_id: string; purpose: "prescription_image" | "patient_code" | "e_prescription"; expires_at: string;
  status: "open" | "filled" | "cancelled" | "expired"; scan?: Scan | null;
}
export interface ScannerPhone {
  device_id: string; account_id: string; member_name: string; platform: "ios" | "android"; label: string | null;
  created_at: string; last_seen_at: string;
}

// --- e-prescriptions ---------------------------------------------------------------------------

export type ErxState = "issued" | "filled" | "cancelled" | "expired";
export interface ErxLine {
  line_no: number; drug_name: string; strength: string | null; form: string | null; dose: string | null;
  frequency: string | null; duration: string | null; as_needed: boolean;
  catalogue_id?: string | null; ingredients?: string | null;
}
/** What a pharmacist decided on an e-prescription, as the doctor's clinic sees it. */
export interface ErxOutcome {
  prescription_id: string; action: "approve" | "override" | "escalate"; note: string | null; created_at: string;
  seen_at: string | null; pharmacy_name: string; pharmacist_name: string;
  findings: { type: string; disposition: string; severity: Severity; resolution: string; reason_code: string | null }[];
}
/** An e-prescription as the clinic that wrote it sees it. */
export interface ClinicErx {
  e_prescription_id: string; doctor_id: string; doctor_name: string; licence_number: string; clinic_name: string;
  patient_id: string; patient_name: string; items: ErxLine[]; note: string | null;
  screening: { outcome: "alert" | "requires_review" | "no_alert"; findings: Finding[]; kb_version: string };
  acknowledgements: { finding_id: string; reason: string }[]; kb_version: string;
  issued_at: string; expires_at: string; state: ErxState; filled_at: string | null; filled_by_name: string | null;
  cancelled_at: string | null; cancel_reason: string | null;
  outcomes?: ErxOutcome[]; intact?: boolean; can?: { cancel: boolean };
}
export interface ClinicErxRow {
  e_prescription_id: string; doctor_id: string; doctor_name: string; patient_id: string; patient_name: string;
  items: ErxLine[]; issued_at: string; expires_at: string; state: ErxState; filled_at: string | null;
  filled_by_name: string | null; outcome_count: number; unseen_outcomes: number;
}
/** An e-prescription as a pharmacy that redeemed its code sees it: what a paper prescription shows. */
export interface PharmacyErx {
  e_prescription_id: string; patient_name: string; doctor_name: string; licence_number: string; clinic_name: string;
  issued_at: string; expires_at: string; state: ErxState; items: ErxLine[]; note: string | null;
}
export interface ErxOrigin {
  e_prescription_id: string; doctor_name: string; licence_number: string; clinic_name: string;
  issued_at: string; expires_at: string; state: ErxState; note: string | null;
}
