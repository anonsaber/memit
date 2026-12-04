-- [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
-- [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.

CREATE TABLE IF NOT EXISTS assets (
    asset_id TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL UNIQUE,
    blob_key TEXT NOT NULL,
    media_type TEXT NOT NULL,
    filename TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    source_email_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pending_emails (
    email_id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL UNIQUE,
    sender TEXT NOT NULL,
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    received_at TEXT NOT NULL,
    raw_asset_id TEXT NOT NULL,
    text_body TEXT NOT NULL,
    attachments_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'claimed', 'submitted', 'cleared')),
    claimed_by TEXT,
    claimed_at TEXT,
    submitted_page_id TEXT,
    submitted_revision INTEGER,
    idempotency_key TEXT,
    cleared_at TEXT,
    FOREIGN KEY (raw_asset_id) REFERENCES assets(asset_id)
);

CREATE INDEX IF NOT EXISTS idx_pending_emails_status
    ON pending_emails (status, received_at);

CREATE TABLE IF NOT EXISTS submission_idempotency (
    idempotency_key TEXT PRIMARY KEY,
    page_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    actor_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
