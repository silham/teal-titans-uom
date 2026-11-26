// Mirrors the Pydantic contracts in project/pharmalens/contracts (see docs/DATA_CONTRACTS.md).

export type Role = "staff" | "pharmacist";
export interface User { username: string; display_name: string; role: Role }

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
export interface Patient {
  patient_id: string; name: string | null; age: number | null; sex: string | null;
  allergies: Allergy[] | null; active_medications: ActiveMedication[] | null;
}
export interface PatientRow {
  patient_id: string; name: string; age: number | null; sex: string | null;
  allergies_known: boolean; medications_known: boolean; allergy_count: number; medication_count: number;
}

export type Status =
  | "processing" | "awaiting_confirmation" | "screening" | "awaiting_decision"
  | "approved" | "approved_with_override" | "escalated" | "failed";

export interface TraceStep { at: string; agent: string; tool: string; summary: string }

export interface Prescription {
  prescription_id: string; patient_id: string; patient_name: string; entry_mode: "image" | "typed"; status: Status;
  has_image: boolean; image_width: number | null; image_height: number | null; extractor: string | null;
  extraction: { unreadable_regions: string[]; image_quality: string | null; prescriber: ExtractedField; date: ExtractedField } | null;
  context_requests: { key: "allergies" | "active_medications"; question: string }[];
  confirmation_note: string | null; trace: TraceStep[]; outcome: "alert" | "requires_review" | "no_alert" | null;
  decision: { action: string; by: string; at: string; note: string | null } | null;
  kb_version: string | null; error: string | null; created_by: string; created_at: string; updated_at: string;
}

export interface Detail {
  prescription: Prescription; patient: Patient | null; items: Item[]; findings: Finding[];
  can: { confirm: boolean; decide: boolean };
}

export interface QueueRow {
  prescription_id: string; patient_id: string; patient_name: string; entry_mode: string; status: Status;
  outcome: string | null; created_by: string; created_at: string; item_count: number; alert_count: number;
  review_count: number; top_severity_rank: number | null; error: string | null;
}

export interface AuditRow {
  id: number; at: string; actor_id: string; actor_role: string; action: string; prescription_id: string | null;
  entity: string | null; before: Record<string, unknown> | null; after: Record<string, unknown> | null;
  reason_code: string | null; note: string | null;
}

export interface Meta {
  kb_version: string; extractor: string; extractor_is_external: boolean;
  override_reasons: Record<string, string>;
  rule_counts: { drugs: number; interactions: number; allergy_classes: number; duplicates: number };
}
