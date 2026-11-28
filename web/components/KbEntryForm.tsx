"use client";

import { useState } from "react";
import { FIELD_LABEL } from "@/lib/kb";
import type { KbBody, KbKind, KbOptions } from "@/lib/types";

const SEVERITIES = ["contraindicated", "major", "moderate"];
const INGREDIENTS = "kb-ingredients";

/** A list typed one item at a time: Enter or leaving the box adds it. */
function ChipInput({ id, values, onChange, suggestions }: {
  id: string; values: string[]; onChange: (v: string[]) => void; suggestions?: boolean;
}) {
  const [text, setText] = useState("");
  function add() {
    const value = text.trim();
    if (value && !values.some((v) => v.toLowerCase() === value.toLowerCase())) onChange([...values, value]);
    setText("");
  }
  return (
    <div>
      {values.length > 0 && (
        <div className="candidates" style={{ marginBottom: "0.35rem" }}>
          {values.map((v) => (
            <button type="button" className="tiny" key={v} aria-label={`Remove ${v}`} onClick={() => onChange(values.filter((x) => x !== v))}>{v} ×</button>
          ))}
        </div>
      )}
      <input id={id} type="text" list={suggestions ? INGREDIENTS : undefined} value={text} placeholder="Type and press Enter"
        onChange={(e) => setText(e.target.value)} onBlur={add}
        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
    </div>
  );
}

export default function KbEntryForm({ kind, value, onChange, options, lockName }: {
  kind: KbKind; value: KbBody; onChange: (body: KbBody) => void; options: KbOptions | null; lockName?: boolean;
}) {
  const set = (key: string, next: KbBody[string]) => onChange({ ...value, [key]: next });
  const text = (key: string, props: { list?: string; placeholder?: string; area?: boolean; disabled?: boolean; full?: boolean } = {}) => (
    <div className={props.full || props.area ? "full" : undefined}>
      <label htmlFor={`kb-${key}`}>{FIELD_LABEL[key]}</label>
      {props.area ? (
        <textarea id={`kb-${key}`} value={(value[key] as string) ?? ""} onChange={(e) => set(key, e.target.value)} placeholder={props.placeholder} />
      ) : (
        <input id={`kb-${key}`} type="text" list={props.list} disabled={props.disabled} value={(value[key] as string) ?? ""}
          placeholder={props.placeholder} onChange={(e) => set(key, e.target.value)} />
      )}
    </div>
  );
  const chips = (key: string, suggestions = false) => (
    <div className="full">
      <label htmlFor={`kb-${key}`}>{FIELD_LABEL[key]}</label>
      <ChipInput id={`kb-${key}`} values={(value[key] as string[]) ?? []} onChange={(v) => set(key, v)} suggestions={suggestions} />
    </div>
  );
  const select = (key: string, choices: [string, string][]) => (
    <div>
      <label htmlFor={`kb-${key}`}>{FIELD_LABEL[key]}</label>
      <select id={`kb-${key}`} value={(value[key] as string) ?? ""} onChange={(e) => set(key, e.target.value || null)}>
        {choices.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
      </select>
    </div>
  );
  const severities: [string, string][] = SEVERITIES.map((s) => [s, s]);
  const dispositions: [string, string][] = [["alert", "Alert"], ["requires_review", "Requires review"]];
  const groups = (value.duplicate_groups as string[]) ?? [];

  return (
    <div className="form-grid">
      <datalist id={INGREDIENTS}>{options?.ingredients.map((i) => <option key={i} value={i} />)}</datalist>
      {kind === "drug" && (
        <>
          {chips("brand_names")}
          {text("active_ingredients", { list: INGREDIENTS, full: true, placeholder: "Paracetamol, or Codeine + Paracetamol" })}
          {text("strength", { placeholder: "500 mg or 120 mg/5 ml" })}
          {text("form", { placeholder: "tablet, capsule, syrup…" })}
          {text("drug_class", { placeholder: "NSAID (non-selective)" })}
          {text("rxcui", { placeholder: "Optional" })}
          {!!options?.duplicate_groups.length && (
            <fieldset className="full">
              <legend>Also counts as a duplicate in these groups</legend>
              {options.duplicate_groups.map((g) => (
                <label key={g.rule_id} className="choice">
                  <input type="checkbox" checked={groups.includes(g.rule_id)}
                    onChange={(e) => set("duplicate_groups", e.target.checked ? [...groups, g.rule_id] : groups.filter((x) => x !== g.rule_id))} />
                  {g.label} <span className="mono small">{g.rule_id}</span>
                </label>
              ))}
            </fieldset>
          )}
        </>
      )}
      {kind === "allergy_class" && (
        <>
          {text("name", { placeholder: "carbapenem", disabled: lockName, full: true })}
          {chips("trigger_ingredients", true)}
          {chips("cross_reactive_ingredients", true)}
          {chips("aliases")}
          {select("trigger_disposition", dispositions)}
          {select("trigger_severity", [["", "—"], ...severities])}
          {select("cross_disposition", [["", "No cross-reactivity"], ...dispositions])}
          {select("cross_severity", [["", "—"], ...severities])}
          {text("cross_reactivity_notes", { area: true })}
          {text("recommended_action", { area: true })}
        </>
      )}
      {kind === "interaction" && (
        <>
          {text("drug_a", { list: INGREDIENTS })}
          {text("drug_b", { list: INGREDIENTS })}
          {select("severity", severities)}
          {text("mechanism_effect", { area: true })}
          {text("recommended_action", { area: true })}
        </>
      )}
      {text("source", { full: true, placeholder: "Label, guideline or study this rests on" })}
      {kind !== "drug" && <p className="muted small full">Ingredients must already be in the catalogue. Add the medicine first if one is missing.</p>}
    </div>
  );
}
