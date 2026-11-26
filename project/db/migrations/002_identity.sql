-- 002: accounts, organisations, memberships and licences replace the two demo users.

DROP TABLE IF EXISTS users;

CREATE TABLE accounts (
    account_id         TEXT PRIMARY KEY,
    email              TEXT NOT NULL,
    phone              TEXT,
    display_name       TEXT NOT NULL,
    password_hash      TEXT,                       -- null until an invited member sets one
    kind               TEXT NOT NULL CHECK (kind IN ('patient', 'professional', 'admin')),
    status             TEXT NOT NULL CHECK (status IN ('pending_email', 'invited', 'active', 'suspended')),
    status_reason      TEXT,
    email_verified_at  TIMESTAMPTZ,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at      TIMESTAMPTZ
);
CREATE UNIQUE INDEX accounts_email_idx ON accounts (lower(email));

CREATE TABLE organisations (
    organisation_id   TEXT PRIMARY KEY,
    kind              TEXT NOT NULL CHECK (kind IN ('pharmacy', 'clinic')),
    name              TEXT NOT NULL,
    licence_number    TEXT NOT NULL,
    address           TEXT,
    phone             TEXT,
    status            TEXT NOT NULL CHECK (status IN ('pending', 'verified', 'rejected', 'suspended')),
    status_reason     TEXT,
    reviewed_by       TEXT REFERENCES accounts,
    reviewed_at       TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX organisations_status_idx ON organisations (status, created_at);

CREATE TABLE memberships (
    account_id       TEXT NOT NULL REFERENCES accounts,
    organisation_id  TEXT NOT NULL REFERENCES organisations,
    roles            TEXT[] NOT NULL CHECK (roles <@ ARRAY['owner', 'pharmacist', 'staff', 'doctor']::TEXT[]
                                            AND cardinality(roles) > 0),
    status           TEXT NOT NULL CHECK (status IN ('active', 'removed')),
    added_by         TEXT REFERENCES accounts,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, organisation_id)
);

-- A pharmacist's or doctor's personal registration. Checked by an admin from the uploaded document.
CREATE TABLE professional_licences (
    licence_id        TEXT PRIMARY KEY,
    account_id        TEXT NOT NULL REFERENCES accounts,
    kind              TEXT NOT NULL CHECK (kind IN ('pharmacist', 'doctor')),
    number            TEXT NOT NULL,
    document_path     TEXT,
    document_type     TEXT,
    status            TEXT NOT NULL CHECK (status IN ('pending', 'verified', 'rejected')),
    status_reason     TEXT,
    reviewed_by       TEXT REFERENCES accounts,
    reviewed_at       TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX professional_licences_account_idx ON professional_licences (account_id);

-- Rotating refresh tokens for the mobile apps. Only a hash is stored.
CREATE TABLE refresh_tokens (
    token_hash       TEXT PRIMARY KEY,
    family_id        TEXT NOT NULL,
    account_id       TEXT NOT NULL REFERENCES accounts,
    organisation_id  TEXT REFERENCES organisations,
    expires_at       TIMESTAMPTZ NOT NULL,
    used_at          TIMESTAMPTZ,
    revoked_at       TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX refresh_tokens_family_idx ON refresh_tokens (family_id);

-- One-time codes: email verification, admin sign-in, consent by OTP, member invitations.
CREATE TABLE otp_challenges (
    challenge_id  TEXT PRIMARY KEY,
    purpose       TEXT NOT NULL CHECK (purpose IN ('email_verify', 'admin_login', 'consent', 'invite')),
    subject_id    TEXT NOT NULL,                  -- account or consent request the code belongs to
    code_hash     TEXT NOT NULL,
    expires_at    TIMESTAMPTZ NOT NULL,
    attempts      INTEGER NOT NULL DEFAULT 0,
    consumed_at   TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX otp_challenges_subject_idx ON otp_challenges (purpose, subject_id, created_at DESC);

-- Patients: an optional account, the NIC (keyed hash for lookup, encrypted copy for display) and vitals.
ALTER TABLE patients ADD COLUMN IF NOT EXISTS account_id     TEXT REFERENCES accounts;
ALTER TABLE patients ADD COLUMN IF NOT EXISTS nic_hash       TEXT;
ALTER TABLE patients ADD COLUMN IF NOT EXISTS nic_encrypted  TEXT;
ALTER TABLE patients ADD COLUMN IF NOT EXISTS date_of_birth  DATE;
ALTER TABLE patients ADD COLUMN IF NOT EXISTS weight_kg      NUMERIC(5, 1);
ALTER TABLE patients ADD COLUMN IF NOT EXISTS height_cm      NUMERIC(5, 1);
ALTER TABLE patients ADD COLUMN IF NOT EXISTS blood_type     TEXT
    CHECK (blood_type IN ('A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'));
CREATE UNIQUE INDEX IF NOT EXISTS patients_nic_hash_idx ON patients (nic_hash) WHERE nic_hash IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS patients_account_idx ON patients (account_id) WHERE account_id IS NOT NULL;

-- Prescriptions belong to an organisation. The patient may be unidentified (no consent, or not registered).
ALTER TABLE prescriptions ADD COLUMN IF NOT EXISTS organisation_id   TEXT REFERENCES organisations;
ALTER TABLE prescriptions ADD COLUMN IF NOT EXISTS consent_grant_id  TEXT;
ALTER TABLE prescriptions ADD COLUMN IF NOT EXISTS patient_label     TEXT;
-- The patient context the screening used, as read through the consent check.
ALTER TABLE prescriptions ADD COLUMN IF NOT EXISTS patient_snapshot  JSONB;
ALTER TABLE prescriptions ALTER COLUMN patient_id DROP NOT NULL;
CREATE INDEX IF NOT EXISTS prescriptions_org_idx ON prescriptions (organisation_id, created_at DESC);

-- Audit rows say which organisation, patient and consent grant an action concerned.
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS organisation_id   TEXT;
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS patient_id        TEXT;
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS consent_grant_id  TEXT;
CREATE INDEX IF NOT EXISTS audit_log_patient_idx ON audit_log (patient_id, id);
CREATE INDEX IF NOT EXISTS audit_log_org_idx ON audit_log (organisation_id, id);
