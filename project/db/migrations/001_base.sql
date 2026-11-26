-- 001: the hackathon prototype schema. Written idempotently so it also applies cleanly
-- to databases created before migrations existed. LangGraph's checkpoint tables are
-- created separately by its own setup().

CREATE TABLE IF NOT EXISTS users (
    username       TEXT PRIMARY KEY,
    display_name   TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('staff', 'pharmacist')),
    password_hash  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS patients (
    patient_id          TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    age                 INTEGER,
    sex                 TEXT,
    -- false = "not known", which is different from "none recorded"
    allergies_known     BOOLEAN NOT NULL DEFAULT false,
    medications_known   BOOLEAN NOT NULL DEFAULT false,
    is_fixture          BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS allergies (
    id             BIGSERIAL PRIMARY KEY,
    patient_id     TEXT NOT NULL REFERENCES patients ON DELETE CASCADE,
    substance      TEXT NOT NULL,
    allergy_class  TEXT,
    reaction       TEXT
);
CREATE INDEX IF NOT EXISTS allergies_patient_idx ON allergies (patient_id);

CREATE TABLE IF NOT EXISTS active_medications (
    id          BIGSERIAL PRIMARY KEY,
    patient_id  TEXT NOT NULL REFERENCES patients ON DELETE CASCADE,
    name        TEXT NOT NULL,
    strength    TEXT,
    dose        TEXT,
    frequency   TEXT
);
CREATE INDEX IF NOT EXISTS active_medications_patient_idx ON active_medications (patient_id);

-- Mirror of data/drug_catalogue.csv, refreshed at start-up. The CSV stays the source of truth.
CREATE TABLE IF NOT EXISTS drugs (
    catalogue_id        TEXT PRIMARY KEY,
    brand_names         TEXT[] NOT NULL,
    active_ingredients  TEXT NOT NULL,
    strength            TEXT NOT NULL,
    form                TEXT NOT NULL,
    rxcui_ingredient    TEXT,
    drug_class          TEXT NOT NULL,
    source              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prescriptions (
    prescription_id   TEXT PRIMARY KEY,
    patient_id        TEXT NOT NULL REFERENCES patients,
    entry_mode        TEXT NOT NULL CHECK (entry_mode IN ('image', 'typed')),
    status            TEXT NOT NULL CHECK (status IN (
                          'processing', 'awaiting_confirmation', 'screening', 'awaiting_decision',
                          'approved', 'approved_with_override', 'escalated', 'failed')),
    image_path        TEXT,
    image_media_type  TEXT,
    image_width       INTEGER,
    image_height      INTEGER,
    extractor         TEXT,
    extraction        JSONB,
    context_requests  JSONB NOT NULL DEFAULT '[]'::jsonb,
    confirmation_note TEXT,
    medications       JSONB,
    trace             JSONB NOT NULL DEFAULT '[]'::jsonb,
    outcome           TEXT CHECK (outcome IN ('alert', 'requires_review', 'no_alert')),
    decision          JSONB,
    kb_version        TEXT,
    error             TEXT,
    created_by        TEXT NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    timings           JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS prescriptions_status_idx ON prescriptions (status, created_at DESC);

CREATE TABLE IF NOT EXISTS prescription_items (
    prescription_id  TEXT NOT NULL REFERENCES prescriptions ON DELETE CASCADE,
    line_no          INTEGER NOT NULL,
    extracted        JSONB NOT NULL,   -- as read, never overwritten
    confirmed        JSONB,            -- after human confirmation
    reconciled       JSONB,            -- Medication Identity result
    bbox             INTEGER[],
    PRIMARY KEY (prescription_id, line_no)
);

CREATE TABLE IF NOT EXISTS findings (
    prescription_id  TEXT NOT NULL REFERENCES prescriptions ON DELETE CASCADE,
    finding_id       TEXT NOT NULL,
    position         INTEGER NOT NULL,
    type             TEXT NOT NULL,
    disposition      TEXT NOT NULL CHECK (disposition IN ('alert', 'requires_review')),
    severity         TEXT CHECK (severity IN ('contraindicated', 'major', 'moderate')),
    rule_refs        TEXT[] NOT NULL,
    subjects         TEXT[] NOT NULL,
    body             JSONB NOT NULL,   -- the full Finding contract
    resolution       TEXT CHECK (resolution IN ('acknowledged', 'overridden', 'escalated')),
    override_reason  TEXT,
    override_note    TEXT,
    PRIMARY KEY (prescription_id, finding_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id               BIGSERIAL PRIMARY KEY,
    at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor_id         TEXT NOT NULL,
    actor_role       TEXT NOT NULL,
    action           TEXT NOT NULL,
    prescription_id  TEXT,
    entity           TEXT,
    before           JSONB,
    after            JSONB,
    reason_code      TEXT,
    note             TEXT,
    kb_version       TEXT
);
CREATE INDEX IF NOT EXISTS audit_log_prescription_idx ON audit_log (prescription_id, id);

-- The audit trail is append-only.
CREATE OR REPLACE FUNCTION audit_log_is_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS audit_log_no_change ON audit_log;
CREATE TRIGGER audit_log_no_change
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_is_append_only();

DROP TRIGGER IF EXISTS audit_log_no_truncate ON audit_log;
CREATE TRIGGER audit_log_no_truncate
    BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_is_append_only();
