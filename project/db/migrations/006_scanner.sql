-- 006: the pharmacy scanner app. A phone is paired to one member of one pharmacy from the web; its
-- tokens can only scan. A web page opens a capture session and the phone fills it; a scan with no
-- session waits in the pharmacy's tray. Patients can show a one-time code instead of their NIC.

-- A paired scanner phone belongs to a member in one organisation.
ALTER TABLE devices ADD COLUMN organisation_id TEXT REFERENCES organisations;

-- Refresh tokens remember what they refresh: a full session or a scanner phone.
ALTER TABLE refresh_tokens ADD COLUMN token_type TEXT NOT NULL DEFAULT 'access'
    CHECK (token_type IN ('access', 'scanner'));
ALTER TABLE refresh_tokens ADD COLUMN device_id TEXT REFERENCES devices;
CREATE INDEX refresh_tokens_device_idx ON refresh_tokens (device_id) WHERE device_id IS NOT NULL;

CREATE TABLE device_pairings (
    pairing_id       TEXT PRIMARY KEY,
    code_hash        TEXT NOT NULL UNIQUE,
    account_id       TEXT NOT NULL REFERENCES accounts,
    organisation_id  TEXT NOT NULL REFERENCES organisations,
    expires_at       TIMESTAMPTZ NOT NULL,
    used_at          TIMESTAMPTZ,
    device_id        TEXT REFERENCES devices,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE capture_sessions (
    session_id       TEXT PRIMARY KEY,
    organisation_id  TEXT NOT NULL REFERENCES organisations,
    account_id       TEXT NOT NULL REFERENCES accounts,   -- who opened it; only their phones can fill it
    purpose          TEXT NOT NULL CHECK (purpose IN ('prescription_image', 'patient_code')),
    status           TEXT NOT NULL CHECK (status IN ('open', 'filled', 'cancelled')),
    scan_id          TEXT,
    expires_at       TIMESTAMPTZ NOT NULL,
    -- The page checks in while it waits; a page that was closed stops counting as waiting, so its
    -- scans go to the tray instead of a page nobody is looking at.
    last_seen_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX capture_sessions_open_idx ON capture_sessions (account_id, organisation_id) WHERE status = 'open';

CREATE TABLE scans (
    scan_id             TEXT PRIMARY KEY,
    organisation_id     TEXT NOT NULL REFERENCES organisations,
    account_id          TEXT NOT NULL REFERENCES accounts,
    device_id           TEXT NOT NULL REFERENCES devices,
    kind                TEXT NOT NULL CHECK (kind IN ('prescription_image', 'patient_code')),
    session_id          TEXT REFERENCES capture_sessions,
    image_path          TEXT,
    image_media_type    TEXT,
    image_width         INTEGER,
    image_height        INTEGER,
    quality             JSONB,              -- the phone's own blur / glare / light checks
    consent_request_id  TEXT REFERENCES consent_requests,
    status              TEXT NOT NULL CHECK (status IN ('waiting', 'used', 'discarded', 'expired')),
    expires_at          TIMESTAMPTZ NOT NULL,
    used_at             TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX scans_tray_idx ON scans (organisation_id, status, created_at DESC);

-- A code the patient's app shows so a pharmacy can find them without typing their NIC. Only a hash is
-- kept, it works once, and making a new one ends the old one.
CREATE TABLE consent_share_codes (
    code_hash        TEXT PRIMARY KEY,
    patient_id       TEXT NOT NULL REFERENCES patients,
    expires_at       TIMESTAMPTZ NOT NULL,
    used_at          TIMESTAMPTZ,
    used_by_org      TEXT REFERENCES organisations,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX consent_share_codes_patient_idx ON consent_share_codes (patient_id) WHERE used_at IS NULL;

-- A consent request can now start from a scanned patient code.
ALTER TABLE consent_requests ADD COLUMN started_via TEXT NOT NULL DEFAULT 'nic' CHECK (started_via IN ('nic', 'patient_code'));
