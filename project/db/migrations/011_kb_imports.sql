-- 011: bulk import of knowledge-base entries from CSV. One row per applied import; the entries it wrote point
-- back to it. The files themselves are not kept, only their names, hashes and row counts.

CREATE TABLE kb_imports (
    import_id          TEXT PRIMARY KEY,
    created_by         TEXT NOT NULL REFERENCES accounts,
    reason             TEXT NOT NULL,
    files              JSONB NOT NULL,   -- [{kind, name, sha256, rows}]
    counts             JSONB NOT NULL,   -- {add, replace, unchanged}
    kb_version_before  TEXT NOT NULL,
    kb_version_after   TEXT NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX kb_imports_recent_idx ON kb_imports (created_at DESC);

ALTER TABLE kb_entries ADD COLUMN import_id TEXT REFERENCES kb_imports;
