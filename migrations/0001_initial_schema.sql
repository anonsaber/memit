-- [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
-- [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
-- [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.

CREATE TABLE IF NOT EXISTS pages (
    page_id TEXT PRIMARY KEY,
    current_revision INTEGER NOT NULL CHECK (current_revision >= 1),
    title TEXT NOT NULL,
    page_kind TEXT NOT NULL,
    policy_ref TEXT NOT NULL,
    read_restricted INTEGER NOT NULL DEFAULT 0 CHECK (read_restricted IN (0, 1)),
    locked_by TEXT,
    locked_at TEXT,
    deleted_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS page_revisions (
    page_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    schema_version INTEGER NOT NULL,
    recorded_at TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    policy_ref TEXT NOT NULL,
    change_note TEXT NOT NULL,
    update_reason TEXT NOT NULL,
    review_by TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (page_id, revision),
    FOREIGN KEY (page_id) REFERENCES pages(page_id)
);

CREATE TABLE IF NOT EXISTS retired_block_ids (
    page_id TEXT NOT NULL,
    block_id TEXT NOT NULL,
    removed_in_revision INTEGER NOT NULL CHECK (removed_in_revision >= 2),
    PRIMARY KEY (page_id, block_id),
    FOREIGN KEY (page_id) REFERENCES pages(page_id)
);

CREATE TABLE IF NOT EXISTS page_blocks (
    page_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    block_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    position INTEGER NOT NULL,
    block_json TEXT NOT NULL,
    PRIMARY KEY (page_id, revision, block_id),
    FOREIGN KEY (page_id, revision) REFERENCES page_revisions(page_id, revision)
);

CREATE INDEX IF NOT EXISTS idx_page_blocks_lookup
    ON page_blocks (page_id, block_id, revision);

CREATE TABLE IF NOT EXISTS page_relations (
    from_page_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    relation_type TEXT NOT NULL,
    to_page_id TEXT NOT NULL,
    PRIMARY KEY (from_page_id, revision, relation_type, to_page_id),
    FOREIGN KEY (from_page_id, revision) REFERENCES page_revisions(page_id, revision)
);

CREATE INDEX IF NOT EXISTS idx_page_relations_target
    ON page_relations (to_page_id, relation_type);

CREATE TABLE IF NOT EXISTS access_rules (
    rule_id TEXT PRIMARY KEY,
    effect TEXT NOT NULL CHECK (effect IN ('allow', 'deny', 'restrict_read')),
    rule_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_logs (
    review_id TEXT PRIMARY KEY,
    page_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    actor_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('approved', 'rejected', 'unavailable')),
    model TEXT NOT NULL,
    latency_ms REAL NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    issues_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_review_logs_page
    ON review_logs (page_id, created_at);
