"use client";

import { formatTime } from "@/lib/api";
import type { Entry, EntryKind, Patient } from "@/lib/types";

export type Section = "allergies" | "active_medications" | "history" | "vitals";

const SECTIONS: { key: Section; title: string; kind: EntryKind; none?: EntryKind; listed: (p: Patient) => unknown[] | null | undefined }[] = [
  { key: "allergies", title: "Allergies", kind: "allergy", none: "no_known_allergies", listed: (p) => p.allergies },
  { key: "active_medications", title: "Current medicines", kind: "medication", none: "no_current_medications", listed: (p) => p.active_medications },
  { key: "history", title: "Conditions", kind: "condition", listed: (p) => p.conditions },
  { key: "vitals", title: "Measurements", kind: "vital", listed: () => [] },
];

const MEASURE: Record<string, [string, string]> = { weight_kg: ["Weight", " kg"], height_cm: ["Height", " cm"], blood_type: ["Blood type", ""] };

export function entryText(entry: Entry): string {
  const b = entry.body;
  switch (entry.kind) {
    case "allergy": return `${b.substance}${b.reaction ? ` (${b.reaction})` : ""}`;
    case "medication": return [b.name, b.strength, b.dose, b.frequency].filter(Boolean).join(" ");
    case "condition": return `${b.name}${b.note ? ` — ${b.note}` : ""}`;
    case "vital": { const [label, unit] = MEASURE[String(b.measure)] ?? [String(b.measure), ""]; return `${label}: ${b.value}${unit}`; }
    case "no_known_allergies": return "No known allergies";
    case "no_current_medications": return "Takes no medicines";
  }
}

/** Who added an entry. A pharmacy or clinic sees only the kind of source, never another organisation's name. */
export function provenance(entry: Entry, viewer: "patient" | "professional"): string {
  if (viewer === "patient") {
    const org = entry.organisation_name ?? "a pharmacy or clinic";
    const who = entry.author_name ? ` (${entry.author_name})` : "";
    switch (entry.source) {
      case "import": return "From your earlier record";
      case "patient": return "Added by you";
      case "doctor": return `Added by ${entry.author_name ?? "a doctor"} at ${org}`;
      case "pharmacy": return entry.origin === "dispensed" ? `Dispensed by ${org}` : `Added by ${org}${who} from what you said there`;
    }
  }
  const own = entry.own_organisation;
  switch (entry.source) {
    case "import": return "Earlier record";
    case "patient": return "Added by the patient";
    case "doctor": return `Recorded by ${own ? "your clinic" : "a doctor"}`;
    case "pharmacy": return `${entry.origin === "dispensed" ? "Dispensed by" : "Reported at"} ${own ? "your pharmacy" : "a pharmacy"}`;
  }
}

function EntryLine({ entry, viewer, actions }: { entry: Entry; viewer: "patient" | "professional"; actions?: React.ReactNode }) {
  const disputed = entry.disputed || Boolean(entry.disputed_at);
  return (
    <li className="entry">
      <div className="entry-main">
        <span>{entryText(entry)}</span>
        {disputed && <span className="pill review" title={entry.dispute_note ?? undefined}>Disputed</span>}
        {actions}
      </div>
      <div className="entry-meta">
        {provenance(entry, viewer)} · {formatTime(entry.created_at)}
        {entry.valid_until && <> · current until {formatTime(entry.valid_until)}</>}
        {disputed && entry.dispute_note && <div>Patient says: “{entry.dispute_note}”</div>}
      </div>
    </li>
  );
}

export default function RecordEntries({ record, entries, viewer, sections, actions, emptyText = "Not recorded" }: {
  record: Patient; entries: Entry[]; viewer: "patient" | "professional"; sections?: Section[];
  actions?: (entry: Entry) => React.ReactNode; emptyText?: string;
}) {
  const shown = SECTIONS.filter((s) => !sections || sections.includes(s.key));
  return (
    <div className="record-grid">
      {shown.map((section) => {
        let items = entries.filter((e) => e.kind === section.kind);
        if (section.key === "vitals") {  // the latest measurement of each kind counts
          const latest = new Map<string, Entry>();
          [...items].sort((a, b) => a.created_at.localeCompare(b.created_at)).forEach((e) => latest.set(String(e.body.measure), e));
          items = [...latest.values()];
        }
        const none = section.none ? entries.find((e) => e.kind === section.none) : undefined;
        const listed = section.listed(record);
        return (
          <div key={section.key}>
            <strong>{section.title}</strong>
            {items.length > 0 ? (
              <ul className="entries">{items.map((e) => <EntryLine key={e.entry_id} entry={e} viewer={viewer} actions={actions?.(e)} />)}</ul>
            ) : none ? (
              <ul className="entries"><EntryLine entry={none} viewer={viewer} actions={actions?.(none)} /></ul>
            ) : listed === null || listed === undefined || section.key === "vitals" || section.key === "history"
              ? <div className="unknown">{emptyText}</div>
              : <div className="muted">None recorded</div>}
          </div>
        );
      })}
    </div>
  );
}
