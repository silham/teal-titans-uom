-- 007: e-prescriptions. A doctor writes a prescription for a patient who has given their clinic
-- consultation consent; it is screened against the record when it is written and sealed when issued.
-- The patient shows it at a pharmacy with a one-time code from their app. Redeeming the code lets that
-- pharmacy start an ordinary review of it (it grants no access to the patient's record). The prescription
-- is filled once, when a pharmacist approves it; the pharmacist's decision goes back to the doctor.

CREATE TABLE e_prescriptions (
    e_prescription_id  TEXT PRIMARY KEY,
    organisation_id    TEXT NOT NULL REFERENCES organisations,   -- the clinic
    doctor_id          TEXT NOT NULL REFERENCES accounts,
    doctor_name        TEXT NOT NULL,                           -- as signed, so a later rename changes nothing
    licence_number     TEXT NOT NULL,                           -- the doctor's verified registration when signed
    patient_id         TEXT NOT NULL REFERENCES patients,
    consent_grant_id   TEXT NOT NULL REFERENCES consent_grants, -- the consultation consent it was written under
    items              JSONB NOT NULL,                          -- the lines as signed
    note               TEXT,                                    -- to the pharmacist
    -- What screening found when it was written, and what the doctor said about each alert. Only the
    -- doctor's clinic sees this: a pharmacy screens again against what it is allowed to see.
    screening          JSONB NOT NULL,
    acknowledgements   JSONB NOT NULL DEFAULT '[]'::jsonb,
    kb_version         TEXT NOT NULL,
    content_hash       TEXT NOT NULL,                           -- sha256 of the signed content
    seal               TEXT NOT NULL,                           -- keyed hash of content_hash, checked on every use
    issued_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at         TIMESTAMPTZ NOT NULL,
    status             TEXT NOT NULL DEFAULT 'issued' CHECK (status IN ('issued', 'filled', 'cancelled')),
    filled_at          TIMESTAMPTZ,
    filled_by_org      TEXT REFERENCES organisations,
    filled_prescription_id TEXT REFERENCES prescriptions,
    cancelled_at       TIMESTAMPTZ,
    cancelled_by       TEXT,
    cancel_reason      TEXT
);
CREATE INDEX e_prescriptions_clinic_idx ON e_prescriptions (organisation_id, issued_at DESC);
CREATE INDEX e_prescriptions_patient_idx ON e_prescriptions (patient_id, issued_at DESC);

-- Signed content never changes and nothing is deleted; only the status moves, once, out of 'issued'.
CREATE FUNCTION e_prescriptions_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RAISE EXCEPTION 'e-prescriptions are never deleted; cancel them instead';
    END IF;
    IF NEW.e_prescription_id <> OLD.e_prescription_id OR NEW.organisation_id <> OLD.organisation_id
       OR NEW.doctor_id <> OLD.doctor_id OR NEW.doctor_name <> OLD.doctor_name
       OR NEW.licence_number <> OLD.licence_number OR NEW.patient_id <> OLD.patient_id
       OR NEW.consent_grant_id <> OLD.consent_grant_id OR NEW.items <> OLD.items
       OR NEW.note IS DISTINCT FROM OLD.note OR NEW.screening <> OLD.screening
       OR NEW.acknowledgements <> OLD.acknowledgements OR NEW.kb_version <> OLD.kb_version
       OR NEW.content_hash <> OLD.content_hash OR NEW.seal <> OLD.seal
       OR NEW.issued_at <> OLD.issued_at OR NEW.expires_at <> OLD.expires_at THEN
        RAISE EXCEPTION 'a signed e-prescription cannot be changed; cancel it and write a new one';
    END IF;
    IF OLD.status <> 'issued' AND (NEW.status <> OLD.status OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.filled_by_org IS DISTINCT FROM OLD.filled_by_org
       OR NEW.filled_prescription_id IS DISTINCT FROM OLD.filled_prescription_id
       OR NEW.cancelled_at IS DISTINCT FROM OLD.cancelled_at OR NEW.cancel_reason IS DISTINCT FROM OLD.cancel_reason) THEN
        RAISE EXCEPTION 'a filled or cancelled e-prescription cannot change';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER e_prescriptions_guard BEFORE UPDATE OR DELETE ON e_prescriptions
    FOR EACH ROW EXECUTE FUNCTION e_prescriptions_guard();
CREATE TRIGGER e_prescriptions_no_truncate BEFORE TRUNCATE ON e_prescriptions
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_is_append_only();

-- A code the patient's app shows for one e-prescription. Only a hash is kept; it works once, for a few
-- minutes, and making a new one ends the old one.
CREATE TABLE e_prescription_codes (
    code_hash          TEXT PRIMARY KEY,
    e_prescription_id  TEXT NOT NULL REFERENCES e_prescriptions,
    expires_at         TIMESTAMPTZ NOT NULL,
    used_at            TIMESTAMPTZ,
    used_by_org        TEXT REFERENCES organisations,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX e_prescription_codes_erx_idx ON e_prescription_codes (e_prescription_id) WHERE used_at IS NULL;

-- A pharmacy that redeemed a code may start reviews of that e-prescription for a while.
CREATE TABLE e_prescription_redemptions (
    redemption_id      TEXT PRIMARY KEY,
    e_prescription_id  TEXT NOT NULL REFERENCES e_prescriptions,
    organisation_id    TEXT NOT NULL REFERENCES organisations,
    account_id         TEXT NOT NULL REFERENCES accounts,
    via                TEXT NOT NULL CHECK (via IN ('typed', 'scanner')),
    consent_request_id TEXT REFERENCES consent_requests,
    expires_at         TIMESTAMPTZ NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX e_prescription_redemptions_idx ON e_prescription_redemptions (e_prescription_id, organisation_id);

-- What each pharmacist decided on it, reported back to the doctor. One row per pharmacy review.
CREATE TABLE e_prescription_outcomes (
    prescription_id    TEXT PRIMARY KEY REFERENCES prescriptions,
    e_prescription_id  TEXT NOT NULL REFERENCES e_prescriptions,
    organisation_id    TEXT NOT NULL REFERENCES organisations,
    pharmacist_id      TEXT NOT NULL REFERENCES accounts,
    action             TEXT NOT NULL CHECK (action IN ('approve', 'override', 'escalate')),
    note               TEXT,
    findings           JSONB NOT NULL DEFAULT '[]'::jsonb,  -- type, severity, drugs, resolution, reason code
    seen_at            TIMESTAMPTZ,                         -- when the doctor's clinic opened it
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX e_prescription_outcomes_erx_idx ON e_prescription_outcomes (e_prescription_id, created_at);

-- A pharmacy review can start from an e-prescription.
ALTER TABLE prescriptions ADD COLUMN e_prescription_id TEXT REFERENCES e_prescriptions;

-- The scanner phone can scan an e-prescription code.
ALTER TABLE scans DROP CONSTRAINT scans_kind_check;
ALTER TABLE scans ADD CONSTRAINT scans_kind_check
    CHECK (kind IN ('prescription_image', 'patient_code', 'e_prescription'));
ALTER TABLE scans ADD COLUMN e_prescription_id TEXT REFERENCES e_prescriptions;
ALTER TABLE capture_sessions DROP CONSTRAINT capture_sessions_purpose_check;
ALTER TABLE capture_sessions ADD CONSTRAINT capture_sessions_purpose_check
    CHECK (purpose IN ('prescription_image', 'patient_code', 'e_prescription'));

-- A consent request can start from a redeemed e-prescription.
ALTER TABLE consent_requests DROP CONSTRAINT consent_requests_started_via_check;
ALTER TABLE consent_requests ADD CONSTRAINT consent_requests_started_via_check
    CHECK (started_via IN ('nic', 'patient_code', 'e_prescription'));
