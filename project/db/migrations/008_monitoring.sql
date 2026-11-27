-- 008: misuse monitoring. Deterministic rules over audit metadata raise alerts; at hard thresholds they pause
-- a member's access to patient records until an administrator reviews it. An AI triage step may rank and
-- summarise open alerts (stored in `triage`), but it never raises, closes or pauses anything.

CREATE TABLE monitor_alerts (
    alert_id         TEXT PRIMARY KEY,
    rule             TEXT NOT NULL,
    subject_kind     TEXT NOT NULL CHECK (subject_kind IN ('member', 'organisation', 'patient', 'admin')),
    -- member: account_id/organisation_id; organisation: organisation_id; patient: patient_id; admin: account_id
    subject_key      TEXT NOT NULL,
    account_id       TEXT REFERENCES accounts,
    organisation_id  TEXT REFERENCES organisations,
    patient_id       TEXT REFERENCES patients,
    severity         TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high')),
    metrics          JSONB NOT NULL,             -- counts and ratios only
    window_start     TIMESTAMPTZ NOT NULL,       -- events counted from here (after any earlier review)
    window_end       TIMESTAMPTZ NOT NULL,
    status           TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'dismissed', 'confirmed')),
    triage           JSONB,                      -- advisory only
    raised_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_by      TEXT REFERENCES accounts,
    reviewed_at      TIMESTAMPTZ,
    review_note      TEXT,
    CHECK ((status = 'open') = (reviewed_at IS NULL))
);
-- One open alert per rule and subject; a later run updates it instead of adding another.
CREATE UNIQUE INDEX monitor_alerts_open_idx ON monitor_alerts (rule, subject_key) WHERE status = 'open';
CREATE INDEX monitor_alerts_reviewed_idx ON monitor_alerts (rule, subject_key, reviewed_at DESC);
CREATE INDEX monitor_alerts_status_idx ON monitor_alerts (status, raised_at DESC);

-- A member whose access to patient records is paused. Prescription work goes on without records.
CREATE TABLE access_pauses (
    pause_id         TEXT PRIMARY KEY,
    account_id       TEXT NOT NULL REFERENCES accounts,
    organisation_id  TEXT NOT NULL REFERENCES organisations,
    alert_id         TEXT REFERENCES monitor_alerts,
    reason           TEXT NOT NULL,
    started_by       TEXT NOT NULL,              -- 'monitor' for an automatic pause
    started_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    lifted_at        TIMESTAMPTZ,
    lifted_by        TEXT REFERENCES accounts,
    lift_note        TEXT
);
CREATE UNIQUE INDEX access_pauses_live_idx ON access_pauses (account_id, organisation_id) WHERE lifted_at IS NULL;

-- The rules read the audit log by action and time, and by actor and time.
CREATE INDEX IF NOT EXISTS audit_log_action_at_idx ON audit_log (action, at);
CREATE INDEX IF NOT EXISTS audit_log_actor_at_idx ON audit_log (actor_id, at);
