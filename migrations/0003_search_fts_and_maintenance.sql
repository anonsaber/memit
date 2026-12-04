-- [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
-- [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.
-- [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
-- [ACCEPTANCE]: 7. Background maintenance supports unattended updates of content, tags and relationships. Factual changes require evidence and automated review. The validity date is presented to readers without requiring reminders.

CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
    page_id UNINDEXED,
    title,
    summary,
    purpose,
    aliases,
    search_phrases,
    symptoms,
    error_messages,
    tags,
    body_text
);

CREATE TABLE IF NOT EXISTS maintenance_runs (
    run_id TEXT PRIMARY KEY,
    trigger_source TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    scanned_page_count INTEGER NOT NULL,
    past_review_by_count INTEGER NOT NULL,
    broken_inclusion_count INTEGER NOT NULL,
    isolated_page_count INTEGER NOT NULL,
    report_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_maintenance_runs_created
    ON maintenance_runs (created_at DESC);
