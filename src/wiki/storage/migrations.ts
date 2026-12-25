/**
 * Forward-only application-layer D1 schema migration engine.
 *
 * Authoritative registry mirroring migrations/0001..0012 identically.
 * Upgrades empty or historical D1 databases lazily on first D1 access,
 * with isolate-level caching (at most 1 read on cold start when up to date,
 * 0 D1 reads on warm requests) and concurrent cold-start deduplication.
 * Downgrades are never performed.
 */

export const LATEST_SCHEMA_VERSION = 12;

export interface AppMigration {
  readonly version: number;
  readonly name: string;
  readonly statements?: readonly string[];
  readonly apply?: (db: D1Database) => Promise<void>;
}

const SCHEMA_MIGRATIONS_TABLE_SQL = `CREATE TABLE IF NOT EXISTS schema_migrations (
  version INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  applied_at TEXT NOT NULL
)`;

async function addColumnIfMissing(
  db: D1Database,
  table: string,
  column: string,
  definition: string,
): Promise<boolean> {
  const info = await db.prepare(`PRAGMA table_info(${table})`).all<{ name?: string }>();
  const cols = new Set((info.results ?? []).map((row) => String(row.name ?? "")));
  if (cols.has(column)) return false;

  try {
    await db.prepare(`ALTER TABLE ${table} ADD COLUMN ${column} ${definition}`).run();
    return true;
  } catch (err) {
    if (String(err).toLowerCase().includes("duplicate column name")) {
      return false;
    }
    throw err;
  }
}

export const APP_MIGRATIONS: readonly AppMigration[] = [
  {
    version: 1,
    name: "0001_initial_schema",
    statements: [
      `CREATE TABLE IF NOT EXISTS pages (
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
      )`,
      `CREATE TABLE IF NOT EXISTS page_revisions (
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
      )`,
      `CREATE TABLE IF NOT EXISTS retired_block_ids (
        page_id TEXT NOT NULL,
        block_id TEXT NOT NULL,
        removed_in_revision INTEGER NOT NULL CHECK (removed_in_revision >= 2),
        PRIMARY KEY (page_id, block_id),
        FOREIGN KEY (page_id) REFERENCES pages(page_id)
      )`,
      `CREATE TABLE IF NOT EXISTS page_blocks (
        page_id TEXT NOT NULL,
        revision INTEGER NOT NULL,
        block_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        position INTEGER NOT NULL,
        block_json TEXT NOT NULL,
        PRIMARY KEY (page_id, revision, block_id),
        FOREIGN KEY (page_id, revision) REFERENCES page_revisions(page_id, revision)
      )`,
      `CREATE INDEX IF NOT EXISTS idx_page_blocks_lookup
        ON page_blocks (page_id, block_id, revision)`,
      `CREATE TABLE IF NOT EXISTS page_relations (
        from_page_id TEXT NOT NULL,
        revision INTEGER NOT NULL,
        relation_type TEXT NOT NULL,
        to_page_id TEXT NOT NULL,
        PRIMARY KEY (from_page_id, revision, relation_type, to_page_id),
        FOREIGN KEY (from_page_id, revision) REFERENCES page_revisions(page_id, revision)
      )`,
      `CREATE INDEX IF NOT EXISTS idx_page_relations_target
        ON page_relations (to_page_id, relation_type)`,
      `CREATE TABLE IF NOT EXISTS access_rules (
        rule_id TEXT PRIMARY KEY,
        effect TEXT NOT NULL CHECK (effect IN ('allow', 'deny', 'restrict_read')),
        rule_json TEXT NOT NULL,
        updated_at TEXT NOT NULL
      )`,
      `CREATE TABLE IF NOT EXISTS review_logs (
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
      )`,
      `CREATE INDEX IF NOT EXISTS idx_review_logs_page
        ON review_logs (page_id, created_at)`,
    ],
  },
  {
    version: 2,
    name: "0002_email_and_assets",
    statements: [
      `CREATE TABLE IF NOT EXISTS assets (
        asset_id TEXT PRIMARY KEY,
        sha256 TEXT NOT NULL UNIQUE,
        blob_key TEXT NOT NULL,
        media_type TEXT NOT NULL,
        filename TEXT NOT NULL,
        size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
        source_email_id TEXT,
        created_at TEXT NOT NULL
      )`,
      `CREATE TABLE IF NOT EXISTS pending_emails (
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
      )`,
      `CREATE INDEX IF NOT EXISTS idx_pending_emails_status
        ON pending_emails (status, received_at)`,
      `CREATE TABLE IF NOT EXISTS submission_idempotency (
        idempotency_key TEXT PRIMARY KEY,
        page_id TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK (revision >= 1),
        actor_id TEXT NOT NULL,
        created_at TEXT NOT NULL
      )`,
    ],
  },
  {
    version: 3,
    name: "0003_search_fts_and_maintenance",
    statements: [
      `CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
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
      )`,
      `CREATE TABLE IF NOT EXISTS maintenance_runs (
        run_id TEXT PRIMARY KEY,
        trigger_source TEXT NOT NULL,
        as_of_date TEXT NOT NULL,
        scanned_page_count INTEGER NOT NULL,
        past_review_by_count INTEGER NOT NULL,
        broken_inclusion_count INTEGER NOT NULL,
        isolated_page_count INTEGER NOT NULL,
        report_json TEXT NOT NULL,
        created_at TEXT NOT NULL
      )`,
      `CREATE INDEX IF NOT EXISTS idx_maintenance_runs_created
        ON maintenance_runs (created_at DESC)`,
    ],
  },
  {
    version: 4,
    name: "0004_page_tags",
    statements: [
      `CREATE TABLE IF NOT EXISTS page_tags (
        page_id TEXT NOT NULL,
        tag TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (page_id, tag),
        FOREIGN KEY (page_id) REFERENCES pages(page_id) ON DELETE CASCADE
      )`,
      `CREATE INDEX IF NOT EXISTS idx_page_tags_tag ON page_tags(tag, page_id)`,
    ],
  },
  {
    version: 5,
    name: "0005_page_sources",
    statements: [
      `CREATE TABLE IF NOT EXISTS page_sources (
        page_id TEXT NOT NULL,
        source_id TEXT NOT NULL,
        source_kind TEXT NOT NULL,
        source_ref TEXT NOT NULL,
        source_locator TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (page_id, source_id),
        FOREIGN KEY (page_id) REFERENCES pages(page_id) ON DELETE CASCADE
      )`,
      `CREATE INDEX IF NOT EXISTS idx_page_sources_ref ON page_sources(source_ref, page_id)`,
    ],
  },
  {
    version: 6,
    name: "0006_users_and_tokens",
    statements: [
      `CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        email TEXT NOT NULL UNIQUE,
        display_name TEXT NOT NULL,
        password_hash TEXT,
        roles_json TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      )`,
      `CREATE TABLE IF NOT EXISTS user_tokens (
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
      )`,
      `CREATE INDEX IF NOT EXISTS idx_user_tokens_hash ON user_tokens(token_hash)`,
      `CREATE INDEX IF NOT EXISTS idx_user_tokens_user_id ON user_tokens(user_id, created_at DESC)`,
    ],
  },
  {
    version: 7,
    name: "0007_email_verified",
    apply: async (db: D1Database) => {
      const added = await addColumnIfMissing(
        db,
        "users",
        "email_verified",
        "INTEGER NOT NULL DEFAULT 0",
      );
      if (added) {
        await db.prepare("UPDATE users SET email_verified = 1").run();
      }
    },
  },
  {
    version: 8,
    name: "0008_site_settings",
    statements: [
      `CREATE TABLE IF NOT EXISTS site_settings (
        setting_key TEXT PRIMARY KEY,
        setting_value TEXT NOT NULL,
        updated_at TEXT NOT NULL
      )`,
    ],
  },
  {
    version: 9,
    name: "0009_oauth",
    statements: [
      `CREATE TABLE IF NOT EXISTS oauth_clients (
        client_id TEXT PRIMARY KEY,
        owner_user_id TEXT,
        client_name TEXT NOT NULL,
        client_secret_prefix TEXT NOT NULL,
        client_secret_hash TEXT NOT NULL,
        redirect_uris_text TEXT NOT NULL,
        revoked_at TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (owner_user_id) REFERENCES users(user_id) ON DELETE CASCADE
      )`,
      `CREATE INDEX IF NOT EXISTS idx_oauth_clients_owner
        ON oauth_clients(owner_user_id, created_at DESC)`,
      `CREATE TABLE IF NOT EXISTS oauth_codes (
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
      )`,
      `CREATE INDEX IF NOT EXISTS idx_oauth_codes_expires ON oauth_codes(expires_at)`,
    ],
  },
  {
    version: 10,
    name: "0010_page_scores",
    statements: [
      `CREATE TABLE IF NOT EXISTS page_scores (
        page_id TEXT PRIMARY KEY,
        revision INTEGER NOT NULL CHECK (revision >= 1),
        scorer_model TEXT NOT NULL,
        overall_score REAL NOT NULL,
        evidence_score REAL NOT NULL,
        grounding_score REAL NOT NULL,
        freshness_score REAL NOT NULL,
        needs_maintenance_prob REAL NOT NULL,
        confidence REAL NOT NULL,
        scored_at TEXT NOT NULL,
        next_review_at TEXT NOT NULL,
        FOREIGN KEY (page_id) REFERENCES pages(page_id) ON DELETE CASCADE
      )`,
      `CREATE INDEX IF NOT EXISTS idx_page_scores_next_review
        ON page_scores(next_review_at ASC)`,
    ],
  },
  {
    version: 11,
    name: "0011_backfill_quality_score",
    statements: [
      `UPDATE page_revisions
       SET payload_json = json_set(payload_json, '$.quality_score', -1)
       WHERE json_type(payload_json, '$.quality_score') IS NULL`,
    ],
  },
  {
    version: 12,
    name: "0012_asset_uploader",
    apply: async (db: D1Database) => {
      await addColumnIfMissing(db, "assets", "uploaded_by", "TEXT");
    },
  },
];

let migratedVersion: number | null = null;
let inFlightMigration: Promise<number> | null = null;

export function resetSchemaMigrationCache(): void {
  migratedVersion = null;
  inFlightMigration = null;
}

async function readCurrentSchemaVersion(db: D1Database): Promise<number> {
  try {
    const row = await db
      .prepare("SELECT MAX(version) AS max_version FROM schema_migrations")
      .first<{ max_version: number | null }>();
    return row?.max_version == null ? 0 : Number(row.max_version);
  } catch (err) {
    if (String(err).toLowerCase().includes("no such table")) {
      await db.prepare(SCHEMA_MIGRATIONS_TABLE_SQL).run();
      return 0;
    }
    throw err;
  }
}

async function runMigrations(db: D1Database): Promise<number> {
  const currentVersion = await readCurrentSchemaVersion(db);
  if (currentVersion >= LATEST_SCHEMA_VERSION) {
    return currentVersion;
  }

  for (const migration of APP_MIGRATIONS) {
    if (migration.version <= currentVersion) continue;

    if (migration.statements && migration.statements.length > 0) {
      if (migration.statements.length === 1) {
        await db.prepare(migration.statements[0]).run();
      } else {
        await db.batch(migration.statements.map((sql) => db.prepare(sql)));
      }
    }

    if (migration.apply) {
      await migration.apply(db);
    }

    await db
      .prepare(
        "INSERT OR REPLACE INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
      )
      .bind(migration.version, migration.name, new Date().toISOString())
      .run();
  }

  return LATEST_SCHEMA_VERSION;
}

/**
 * Ensures the D1 database is migrated forward to at least LATEST_SCHEMA_VERSION.
 * Returns the active schema version (>= LATEST_SCHEMA_VERSION).
 */
export async function ensureD1Migrations(db: D1Database): Promise<number> {
  if (migratedVersion !== null && migratedVersion >= LATEST_SCHEMA_VERSION) {
    return migratedVersion;
  }

  if (inFlightMigration !== null) {
    return inFlightMigration;
  }

  inFlightMigration = runMigrations(db)
    .then((version) => {
      migratedVersion = version;
      return version;
    })
    .finally(() => {
      inFlightMigration = null;
    });

  return inFlightMigration;
}
