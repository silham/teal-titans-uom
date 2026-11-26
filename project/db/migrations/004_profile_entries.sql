-- 004: the patient record as entries, each saying who added it; and dispensing records.
--
-- An entry is never deleted and its content never changes. It can be ended (no longer true, with who
-- and why), marked as entered in error by its author, or disputed by the patient. "Not known" is the
-- absence of entries; "none" is an explicit `no_known_allergies` / `no_current_medications` entry,
-- which a later open-ended allergy or medicine entry ends (a dispensed course only shows over it).

CREATE TABLE profile_entries (
    entry_id          TEXT PRIMARY KEY,
    patient_id        TEXT NOT NULL REFERENCES patients,
    kind              TEXT NOT NULL CHECK (kind IN ('allergy', 'medication', 'condition', 'vital',
                                                    'no_known_allergies', 'no_current_medications')),
    body              JSONB NOT NULL DEFAULT '{}'::jsonb,
    source            TEXT NOT NULL CHECK (source IN ('patient', 'doctor', 'pharmacy', 'import')),
    origin            TEXT NOT NULL CHECK (origin IN ('self_reported', 'counter_report', 'dispensed',
                                                      'clinician', 'imported')),
    author_id         TEXT REFERENCES accounts,
    organisation_id   TEXT REFERENCES organisations,
    prescription_id   TEXT REFERENCES prescriptions,
    consent_grant_id  TEXT REFERENCES consent_grants,
    valid_until       TIMESTAMPTZ,              -- a dispensed course stops counting as current by itself
    status            TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'ended', 'entered_in_error')),
    ended_at          TIMESTAMPTZ,
    ended_by          TEXT,
    ended_by_role     TEXT,
    end_reason        TEXT,
    superseded_by     TEXT REFERENCES profile_entries,
    disputed_at       TIMESTAMPTZ,
    disputed_by       TEXT,
    dispute_note      TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX profile_entries_patient_idx ON profile_entries (patient_id, status, kind);

CREATE FUNCTION profile_entries_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RAISE EXCEPTION 'profile entries are never deleted; end them instead';
    END IF;
    IF NEW.entry_id <> OLD.entry_id OR NEW.patient_id <> OLD.patient_id OR NEW.kind <> OLD.kind
       OR NEW.body <> OLD.body OR NEW.source <> OLD.source OR NEW.origin <> OLD.origin
       OR NEW.author_id IS DISTINCT FROM OLD.author_id OR NEW.organisation_id IS DISTINCT FROM OLD.organisation_id
       OR NEW.prescription_id IS DISTINCT FROM OLD.prescription_id
       OR NEW.consent_grant_id IS DISTINCT FROM OLD.consent_grant_id
       OR NEW.valid_until IS DISTINCT FROM OLD.valid_until OR NEW.created_at <> OLD.created_at THEN
        RAISE EXCEPTION 'a profile entry cannot be changed; add a new entry instead';
    END IF;
    IF OLD.status <> 'active' AND (NEW.status <> OLD.status OR NEW.ended_at IS DISTINCT FROM OLD.ended_at
       OR NEW.ended_by IS DISTINCT FROM OLD.ended_by OR NEW.end_reason IS DISTINCT FROM OLD.end_reason
       OR NEW.superseded_by IS DISTINCT FROM OLD.superseded_by) THEN
        RAISE EXCEPTION 'an ended profile entry cannot be reopened or changed';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER profile_entries_guard BEFORE UPDATE OR DELETE ON profile_entries
    FOR EACH ROW EXECUTE FUNCTION profile_entries_guard();
CREATE TRIGGER profile_entries_no_truncate BEFORE TRUNCATE ON profile_entries
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_is_append_only();

-- What a pharmacy gave out, kept even when the patient was not identified.
CREATE TABLE dispense_records (
    dispense_id       TEXT PRIMARY KEY,
    prescription_id   TEXT NOT NULL UNIQUE REFERENCES prescriptions,
    organisation_id   TEXT NOT NULL REFERENCES organisations,
    patient_id        TEXT REFERENCES patients,
    consent_grant_id  TEXT REFERENCES consent_grants,
    pharmacist_id     TEXT NOT NULL REFERENCES accounts,
    decision          TEXT NOT NULL CHECK (decision IN ('approve', 'override')),
    items             JSONB NOT NULL,
    added_to_record   BOOLEAN NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX dispense_records_patient_idx ON dispense_records (patient_id, created_at DESC);
CREATE INDEX dispense_records_org_idx ON dispense_records (organisation_id, created_at DESC);

CREATE TRIGGER dispense_records_no_change BEFORE UPDATE OR DELETE ON dispense_records
    FOR EACH ROW EXECUTE FUNCTION audit_log_is_append_only();
CREATE TRIGGER dispense_records_no_truncate BEFORE TRUNCATE ON dispense_records
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_is_append_only();

-- Move the existing record into entries. On a new database these tables are empty and the seed writes
-- entries directly.
INSERT INTO profile_entries (entry_id, patient_id, kind, body, source, origin)
SELECT 'pe_import_allergy_' || id, patient_id, 'allergy',
       jsonb_strip_nulls(jsonb_build_object('substance', substance, 'allergy_class', allergy_class,
                                            'reaction', reaction)),
       'import', 'imported'
FROM allergies;

INSERT INTO profile_entries (entry_id, patient_id, kind, body, source, origin)
SELECT 'pe_import_medication_' || id, patient_id, 'medication',
       jsonb_strip_nulls(jsonb_build_object('name', name, 'strength', strength, 'dose', dose,
                                            'frequency', frequency)),
       'import', 'imported'
FROM active_medications;

INSERT INTO profile_entries (entry_id, patient_id, kind, source, origin)
SELECT 'pe_import_nka_' || p.patient_id, p.patient_id, 'no_known_allergies', 'import', 'imported'
FROM patients p
WHERE p.allergies_known AND NOT EXISTS (SELECT 1 FROM allergies a WHERE a.patient_id = p.patient_id);

INSERT INTO profile_entries (entry_id, patient_id, kind, source, origin)
SELECT 'pe_import_ncm_' || p.patient_id, p.patient_id, 'no_current_medications', 'import', 'imported'
FROM patients p
WHERE p.medications_known AND NOT EXISTS (SELECT 1 FROM active_medications m WHERE m.patient_id = p.patient_id);

INSERT INTO profile_entries (entry_id, patient_id, kind, body, source, origin, author_id)
SELECT 'pe_import_' || v.measure || '_' || p.patient_id, p.patient_id, 'vital',
       jsonb_build_object('measure', v.measure, 'value', v.value),
       CASE WHEN p.account_id IS NULL THEN 'import' ELSE 'patient' END,
       CASE WHEN p.account_id IS NULL THEN 'imported' ELSE 'self_reported' END,
       p.account_id
FROM patients p
CROSS JOIN LATERAL (VALUES ('weight_kg', to_jsonb(p.weight_kg)), ('height_cm', to_jsonb(p.height_cm)),
                           ('blood_type', to_jsonb(p.blood_type))) AS v(measure, value)
WHERE v.value IS NOT NULL AND v.value <> 'null'::jsonb;

DROP TABLE allergies;
DROP TABLE active_medications;
ALTER TABLE patients DROP COLUMN allergies_known, DROP COLUMN medications_known,
                     DROP COLUMN weight_kg, DROP COLUMN height_cm, DROP COLUMN blood_type;
