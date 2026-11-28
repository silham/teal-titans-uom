-- 010: community knowledge base. Doctors suggest medicines, allergy classes, interactions and corrections; other
-- doctors review them; an AI step gathers evidence (stored in `ai_check`, advisory only); an administrator
-- decides. Approved entries form an overlay over the curated CSV files. Doctors and pharmacists flag problems.

CREATE SEQUENCE kb_drug_key_seq;          -- community medicines: C0001, ...
CREATE SEQUENCE kb_interaction_key_seq;   -- community interactions: CI001, ...

CREATE TABLE kb_proposals (
    proposal_id      TEXT PRIMARY KEY,
    kind             TEXT NOT NULL CHECK (kind IN ('drug', 'allergy_class', 'interaction')),
    action           TEXT NOT NULL CHECK (action IN ('add', 'change', 'retire')),
    target_key       TEXT,                       -- the entry changed or retired; set on approval for an addition
    title            TEXT NOT NULL,
    body             JSONB NOT NULL,
    rationale        TEXT NOT NULL,
    reference_links  JSONB NOT NULL DEFAULT '[]',
    proposed_by      TEXT NOT NULL REFERENCES accounts,
    organisation_id  TEXT NOT NULL REFERENCES organisations,
    status           TEXT NOT NULL DEFAULT 'peer_review' CHECK (status IN
                         ('peer_review', 'awaiting_admin', 'peer_declined', 'approved', 'rejected', 'returned',
                          'withdrawn')),
    peer_outcome     TEXT CHECK (peer_outcome IN ('agreed', 'declined', 'incomplete', 'no_reviewers')),
    validation       JSONB,
    impact           JSONB,
    ai_check         JSONB,                      -- advisory only; nothing reads it to change a status
    decided_by       TEXT REFERENCES accounts,
    decided_at       TIMESTAMPTZ,
    decision_reason  TEXT,
    admin_edits      JSONB,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX kb_proposals_status_idx ON kb_proposals (status, created_at);
CREATE INDEX kb_proposals_proposer_idx ON kb_proposals (proposed_by, created_at DESC);

CREATE TABLE kb_review_invites (
    proposal_id  TEXT NOT NULL REFERENCES kb_proposals,
    account_id   TEXT NOT NULL REFERENCES accounts,
    invited_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (proposal_id, account_id)
);

CREATE TABLE kb_reviews (
    proposal_id      TEXT NOT NULL REFERENCES kb_proposals,
    reviewer_id      TEXT NOT NULL REFERENCES accounts,
    organisation_id  TEXT NOT NULL REFERENCES organisations,
    verdict          TEXT NOT NULL CHECK (verdict IN ('agree', 'disagree', 'unsure')),
    comment          TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (proposal_id, reviewer_id)
);

-- The overlay. Every version of every entry is kept; the live one has no superseded_at. A 'replace' or 'retire'
-- row with a curated key overrides or hides the CSV entry.
CREATE TABLE kb_entries (
    entry_id       TEXT PRIMARY KEY,
    kind           TEXT NOT NULL CHECK (kind IN ('drug', 'allergy_class', 'interaction')),
    key            TEXT NOT NULL,
    op             TEXT NOT NULL CHECK (op IN ('add', 'replace', 'retire')),
    body           JSONB NOT NULL,
    origin         TEXT NOT NULL CHECK (origin IN ('community', 'admin')),
    proposal_id    TEXT REFERENCES kb_proposals,
    reason         TEXT NOT NULL,
    created_by     TEXT NOT NULL REFERENCES accounts,
    ai_check       JSONB,                        -- advisory only, for direct administrator changes
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    superseded_at  TIMESTAMPTZ
);
CREATE UNIQUE INDEX kb_entries_live_idx ON kb_entries (kind, key) WHERE superseded_at IS NULL;
CREATE INDEX kb_entries_history_idx ON kb_entries (kind, key, created_at DESC);

-- Bumped with every change to the overlay; workers reload when it moves. Also the lock that serialises changes.
CREATE TABLE kb_revision (
    singleton   BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    revision    BIGINT NOT NULL,
    kb_version  TEXT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO kb_revision (revision) VALUES (0);

CREATE TABLE kb_flags (
    flag_id          TEXT PRIMARY KEY,
    target_type      TEXT NOT NULL CHECK (target_type IN ('entry', 'proposal')),
    kind             TEXT CHECK (kind IN ('drug', 'allergy_class', 'interaction', 'duplicate')),
    key              TEXT,
    proposal_id      TEXT REFERENCES kb_proposals,
    category         TEXT NOT NULL CHECK (category IN
                         ('incorrect', 'incomplete', 'outdated', 'unsafe', 'duplicate', 'other')),
    note             TEXT NOT NULL,
    raised_by        TEXT REFERENCES accounts,        -- NULL: raised by the platform's AI check
    organisation_id  TEXT REFERENCES organisations,
    status           TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'dismissed', 'resolved')),
    resolution       TEXT,
    resolved_by      TEXT REFERENCES accounts,
    resolved_at      TIMESTAMPTZ,
    raised_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((target_type = 'entry' AND kind IS NOT NULL AND key IS NOT NULL AND proposal_id IS NULL)
        OR (target_type = 'proposal' AND proposal_id IS NOT NULL)),
    CHECK ((status = 'open') = (resolved_at IS NULL))
);
CREATE INDEX kb_flags_status_idx ON kb_flags (status, raised_at DESC);
CREATE INDEX kb_flags_entry_idx ON kb_flags (kind, key) WHERE status = 'open';
-- One open flag per member per target.
CREATE UNIQUE INDEX kb_flags_one_open_idx
    ON kb_flags (raised_by, target_type, COALESCE(kind, ''), COALESCE(key, ''), COALESCE(proposal_id, ''))
    WHERE status = 'open';

-- Public reference data fetched for the AI evidence step. No patient data is ever sent or stored here.
CREATE TABLE kb_source_cache (
    source      TEXT NOT NULL,
    query       TEXT NOT NULL,
    response    JSONB NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (source, query)
);

-- Overlay entries the last build had to leave out (for example after the curated files changed).
CREATE TABLE kb_problems (
    entry_id  TEXT PRIMARY KEY REFERENCES kb_entries,
    problem   TEXT NOT NULL,
    seen_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
