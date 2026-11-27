-- 005: phones signed in to a PharmaLens app, and where to send their push notifications.
-- The pharmacy scanner app (phase 3b) will pair its phones here too.

CREATE TABLE devices (
    device_id     TEXT PRIMARY KEY,
    account_id    TEXT NOT NULL REFERENCES accounts,
    app           TEXT NOT NULL CHECK (app IN ('patient', 'scanner')),
    platform      TEXT NOT NULL CHECK (platform IN ('ios', 'android')),
    push_token    TEXT,
    label         TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_at    TIMESTAMPTZ
);
CREATE INDEX devices_account_idx ON devices (account_id) WHERE revoked_at IS NULL;
-- A push token belongs to one live device: a phone that signs in to another account takes it over.
CREATE UNIQUE INDEX devices_push_token_idx ON devices (push_token) WHERE revoked_at IS NULL AND push_token IS NOT NULL;
