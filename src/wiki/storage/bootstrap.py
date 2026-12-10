"""Idempotent schema bootstrap fallback for D1 and SQLite.

Ensures first-time 1-click deployments work immediately on /admin even before
`wrangler d1 migrations apply` has been run manually.

# [PLANS]: 8. Provide idempotent schema bootstrap fallback for fresh D1 databases.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # sqlite3 loads only for local/SQLite paths, not D1 Workers.
    import sqlite3

OAUTH_BOOTSTRAP_STATEMENTS: tuple[str, ...] = (
    """CREATE TABLE IF NOT EXISTS oauth_clients (
    client_id TEXT PRIMARY KEY,
    owner_user_id TEXT,
    client_name TEXT NOT NULL,
    client_secret_prefix TEXT NOT NULL,
    client_secret_hash TEXT NOT NULL,
    redirect_uris_text TEXT NOT NULL,
    revoked_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (owner_user_id) REFERENCES users(user_id) ON DELETE CASCADE
)""",
    """CREATE INDEX IF NOT EXISTS idx_oauth_clients_owner
    ON oauth_clients(owner_user_id, created_at DESC)""",
    """CREATE TABLE IF NOT EXISTS oauth_codes (
    code_hash TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    redirect_uri TEXT NOT NULL,
    scope TEXT NOT NULL,
    code_challenge TEXT NOT NULL,
    code_challenge_method TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (client_id) REFERENCES oauth_clients(client_id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
)""",
    """CREATE INDEX IF NOT EXISTS idx_oauth_codes_expires
    ON oauth_codes(expires_at)""",
)

BOOTSTRAP_STATEMENTS: tuple[str, ...] = (
    """CREATE TABLE IF NOT EXISTS pages (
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
)""",
    """CREATE TABLE IF NOT EXISTS page_revisions (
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
)""",
    """CREATE TABLE IF NOT EXISTS retired_block_ids (
    page_id TEXT NOT NULL,
    block_id TEXT NOT NULL,
    removed_in_revision INTEGER NOT NULL CHECK (removed_in_revision >= 2),
    PRIMARY KEY (page_id, block_id),
    FOREIGN KEY (page_id) REFERENCES pages(page_id)
)""",
    """CREATE TABLE IF NOT EXISTS page_blocks (
    page_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    block_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    position INTEGER NOT NULL,
    block_json TEXT NOT NULL,
    PRIMARY KEY (page_id, revision, block_id),
    FOREIGN KEY (page_id, revision) REFERENCES page_revisions(page_id, revision)
)""",
    """CREATE INDEX IF NOT EXISTS idx_page_blocks_lookup
    ON page_blocks (page_id, block_id, revision)""",
    """CREATE TABLE IF NOT EXISTS page_relations (
    from_page_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    relation_type TEXT NOT NULL,
    to_page_id TEXT NOT NULL,
    PRIMARY KEY (from_page_id, revision, relation_type, to_page_id),
    FOREIGN KEY (from_page_id, revision) REFERENCES page_revisions(page_id, revision)
)""",
    """CREATE INDEX IF NOT EXISTS idx_page_relations_target
    ON page_relations (to_page_id, relation_type)""",
    """CREATE TABLE IF NOT EXISTS access_rules (
    rule_id TEXT PRIMARY KEY,
    effect TEXT NOT NULL CHECK (effect IN ('allow', 'deny', 'restrict_read')),
    rule_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
)""",
    """CREATE TABLE IF NOT EXISTS review_logs (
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
)""",
    """CREATE INDEX IF NOT EXISTS idx_review_logs_page
    ON review_logs (page_id, created_at)""",
    """CREATE TABLE IF NOT EXISTS assets (
    asset_id TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL UNIQUE,
    blob_key TEXT NOT NULL,
    media_type TEXT NOT NULL,
    filename TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    source_email_id TEXT,
    created_at TEXT NOT NULL
)""",
    """CREATE TABLE IF NOT EXISTS pending_emails (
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
)""",
    """CREATE INDEX IF NOT EXISTS idx_pending_emails_status
    ON pending_emails (status, received_at)""",
    """CREATE TABLE IF NOT EXISTS submission_idempotency (
    idempotency_key TEXT PRIMARY KEY,
    page_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    actor_id TEXT NOT NULL,
    created_at TEXT NOT NULL
)""",
    """CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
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
)""",
    """CREATE TABLE IF NOT EXISTS maintenance_runs (
    run_id TEXT PRIMARY KEY,
    trigger_source TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    scanned_page_count INTEGER NOT NULL,
    past_review_by_count INTEGER NOT NULL,
    broken_inclusion_count INTEGER NOT NULL,
    isolated_page_count INTEGER NOT NULL,
    report_json TEXT NOT NULL,
    created_at TEXT NOT NULL
)""",
    """CREATE INDEX IF NOT EXISTS idx_maintenance_runs_created
    ON maintenance_runs (created_at DESC)""",
    """CREATE TABLE IF NOT EXISTS page_tags (
    page_id TEXT NOT NULL,
    tag TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (page_id, tag),
    FOREIGN KEY (page_id) REFERENCES pages(page_id) ON DELETE CASCADE
)""",
    """CREATE INDEX IF NOT EXISTS idx_page_tags_tag ON page_tags(tag, page_id)""",
    """CREATE TABLE IF NOT EXISTS page_sources (
    page_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    source_locator TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (page_id, source_id),
    FOREIGN KEY (page_id) REFERENCES pages(page_id) ON DELETE CASCADE
)""",
    """CREATE INDEX IF NOT EXISTS idx_page_sources_ref ON page_sources(source_ref, page_id)""",
    """CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT,
    roles_json TEXT NOT NULL,
    status TEXT NOT NULL,
    email_verified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)""",
    """CREATE TABLE IF NOT EXISTS user_tokens (
    token_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    token_kind TEXT NOT NULL,
    token_prefix TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT,
    last_used_at TEXT,
    revoked_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
)""",
    """CREATE INDEX IF NOT EXISTS idx_user_tokens_hash ON user_tokens(token_hash)""",
    """CREATE INDEX IF NOT EXISTS idx_user_tokens_user_id ON user_tokens(user_id, created_at DESC)""",
    """CREATE TABLE IF NOT EXISTS site_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL,
    updated_at TEXT NOT NULL
)""",
    *OAUTH_BOOTSTRAP_STATEMENTS,
)


async def ensure_d1_oauth_schema(db: Any) -> None:
    """Idempotently ensure OAuth tables exist on an existing D1 database."""
    prepared = [db.prepare(statement) for statement in OAUTH_BOOTSTRAP_STATEMENTS]
    await db.batch(prepared)


def ensure_sqlite_schema(conn: sqlite3.Connection) -> None:
    """Idempotently create all Memit tables and indexes on a SQLite connection."""
    for statement in BOOTSTRAP_STATEMENTS:
        conn.execute(statement)
    cols = {str(row[1]) for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "email_verified" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE users SET email_verified = 1")
    conn.commit()


async def ensure_d1_schema(db: Any) -> None:
    """Idempotently create all Memit tables and indexes on a Cloudflare D1 binding."""
    prepared = [db.prepare(statement) for statement in BOOTSTRAP_STATEMENTS]
    await db.batch(prepared)
    info = await db.prepare("PRAGMA table_info(users)").all()
    raw_results = getattr(info, "results", None)
    if raw_results is None:
        rows: list[Any] = []
    elif hasattr(raw_results, "to_py"):
        rows = raw_results.to_py()
    else:
        rows = list(raw_results)
    cols = {str(row["name"]) for row in rows if isinstance(row, dict) and "name" in row}
    if cols and "email_verified" not in cols:
        await db.batch(
            [
                db.prepare("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0"),
                db.prepare("UPDATE users SET email_verified = 1"),
            ]
        )
