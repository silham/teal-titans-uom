-- 009: running as several workers. Sign-in failures and the monitoring schedule live in the database, so
-- every worker sees the same counts and the checks run once per interval however many workers there are.

-- Failed sign-ins. `key_hash` is a keyed hash of "id:<identifier>" or "ip:<address>"; no email or address is stored.
CREATE TABLE login_failures (
    id        BIGSERIAL PRIMARY KEY,
    key_hash  TEXT NOT NULL,
    at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX login_failures_key_idx ON login_failures (key_hash, at);

-- When a scheduled job last ran; a worker runs the job only if it wins the update.
CREATE TABLE job_runs (
    job        TEXT PRIMARY KEY,
    last_run   TIMESTAMPTZ NOT NULL
);
