-- 003: consent. A request is what a pharmacy or doctor asks for; a grant exists only after the patient agrees.

CREATE TABLE consent_requests (
    request_id        TEXT PRIMARY KEY,
    organisation_id   TEXT NOT NULL REFERENCES organisations,
    requested_by      TEXT NOT NULL REFERENCES accounts,
    -- null when the NIC matched no registered patient; the requester is never told which
    patient_id        TEXT REFERENCES patients,
    nic_hash          TEXT NOT NULL,
    purpose           TEXT NOT NULL CHECK (purpose IN ('dispense', 'consult')),
    scope             TEXT[] NOT NULL,
    duration_hours    INTEGER NOT NULL CHECK (duration_hours > 0),
    status            TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'denied', 'expired', 'locked', 'cancelled')),
    otp_challenge_id  TEXT REFERENCES otp_challenges,
    grant_id          TEXT,
    decided_via       TEXT CHECK (decided_via IN ('app', 'otp', 'existing_grant')),
    expires_at        TIMESTAMPTZ NOT NULL,       -- the request itself; the grant has its own expiry
    decided_at        TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX consent_requests_requester_idx ON consent_requests (requested_by, created_at DESC);
CREATE INDEX consent_requests_org_idx ON consent_requests (organisation_id, created_at DESC);
CREATE INDEX consent_requests_patient_idx ON consent_requests (patient_id, status);

CREATE TABLE consent_grants (
    grant_id          TEXT PRIMARY KEY,
    patient_id        TEXT NOT NULL REFERENCES patients,
    organisation_id   TEXT NOT NULL REFERENCES organisations,
    purpose           TEXT NOT NULL CHECK (purpose IN ('dispense', 'consult')),
    scope             TEXT[] NOT NULL,
    method            TEXT NOT NULL CHECK (method IN ('app', 'otp', 'demo')),
    request_id        TEXT REFERENCES consent_requests,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at        TIMESTAMPTZ NOT NULL,
    revoked_at        TIMESTAMPTZ,
    revoked_by        TEXT REFERENCES accounts
);
CREATE INDEX consent_grants_lookup_idx ON consent_grants (patient_id, organisation_id, purpose);
