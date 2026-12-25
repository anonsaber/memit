import { describe, expect, it } from "vitest";
import { createWorkerApp } from "../src/index.js";
import {
  APP_MIGRATIONS,
  LATEST_SCHEMA_VERSION,
  ensureD1Migrations,
  resetSchemaMigrationCache,
} from "../src/wiki/storage/migrations.js";
import { getTestEnv } from "./helpers.js";

const ALL_TABLES_DROP_ORDER = [
  "pages_fts",
  "page_scores",
  "oauth_codes",
  "oauth_clients",
  "site_settings",
  "user_tokens",
  "users",
  "page_sources",
  "page_tags",
  "maintenance_runs",
  "submission_idempotency",
  "pending_emails",
  "assets",
  "review_logs",
  "access_rules",
  "page_relations",
  "page_blocks",
  "retired_block_ids",
  "page_revisions",
  "pages",
  "schema_migrations",
  "d1_migrations",
] as const;

const EXPECTED_TABLES = [
  "schema_migrations",
  "pages",
  "page_revisions",
  "retired_block_ids",
  "page_blocks",
  "page_relations",
  "access_rules",
  "review_logs",
  "assets",
  "pending_emails",
  "submission_idempotency",
  "pages_fts",
  "maintenance_runs",
  "page_tags",
  "page_sources",
  "users",
  "user_tokens",
  "site_settings",
  "oauth_clients",
  "oauth_codes",
  "page_scores",
] as const;

async function wipeDatabase(db: D1Database): Promise<void> {
  resetSchemaMigrationCache();
  for (const table of ALL_TABLES_DROP_ORDER) {
    await db.prepare(`DROP TABLE IF EXISTS ${table}`).run();
  }
}

async function applyRealMigrationsUpTo(db: D1Database, maxVersion: number): Promise<void> {
  const { TEST_MIGRATIONS } = getTestEnv();
  const subset = TEST_MIGRATIONS.slice(0, maxVersion);
  for (const migration of subset) {
    for (const query of migration.queries) {
      const trimmed = query.trim();
      if (trimmed) {
        await db.prepare(trimmed).run();
      }
    }
  }
}

async function listTables(db: D1Database): Promise<Set<string>> {
  const res = await db
    .prepare("SELECT name FROM sqlite_master WHERE type = 'table'")
    .all<{ name: string }>();
  return new Set((res.results ?? []).map((r) => r.name));
}

async function listColumns(db: D1Database, table: string): Promise<Set<string>> {
  const res = await db.prepare(`PRAGMA table_info(${table})`).all<{ name: string }>();
  return new Set((res.results ?? []).map((r) => r.name));
}

async function listAppliedVersions(db: D1Database): Promise<number[]> {
  const res = await db
    .prepare("SELECT version FROM schema_migrations ORDER BY version ASC")
    .all<{ version: number }>();
  return (res.results ?? []).map((r) => Number(r.version));
}

describe("Application-layer D1 forward-only migration engine", () => {
  it("matches the exact number of SQL files in migrations/", () => {
    const { TEST_MIGRATIONS } = getTestEnv();
    expect(TEST_MIGRATIONS.length).toBe(LATEST_SCHEMA_VERSION);
    expect(APP_MIGRATIONS.length).toBe(LATEST_SCHEMA_VERSION);
  });

  it("upgrades an empty database (v0) cleanly to v12", async () => {
    const { WIKI_DB: db } = getTestEnv();
    await wipeDatabase(db);

    const version = await ensureD1Migrations(db);
    expect(version).toBe(LATEST_SCHEMA_VERSION);

    const tables = await listTables(db);
    for (const expected of EXPECTED_TABLES) {
      expect(tables.has(expected)).toBe(true);
    }

    expect((await listColumns(db, "users")).has("email_verified")).toBe(true);
    expect((await listColumns(db, "assets")).has("uploaded_by")).toBe(true);
    expect(await listAppliedVersions(db)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
  });

  it("upgrades from v1, v2, and v3 historical checkpoints to v12", async () => {
    const { WIKI_DB: db } = getTestEnv();

    for (const checkpoint of [1, 2, 3]) {
      await wipeDatabase(db);
      await applyRealMigrationsUpTo(db, checkpoint);

      const version = await ensureD1Migrations(db);
      expect(version).toBe(LATEST_SCHEMA_VERSION);

      const tables = await listTables(db);
      for (const expected of EXPECTED_TABLES) {
        expect(tables.has(expected)).toBe(true);
      }
      expect((await listColumns(db, "users")).has("email_verified")).toBe(true);
      expect((await listColumns(db, "assets")).has("uploaded_by")).toBe(true);
      expect(await listAppliedVersions(db)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
    }
  });

  it("upgrades from v6 with an existing user row lacking email_verified and applies 0007 backfill", async () => {
    const { WIKI_DB: db } = getTestEnv();
    await wipeDatabase(db);
    await applyRealMigrationsUpTo(db, 6);

    expect((await listColumns(db, "users")).has("email_verified")).toBe(false);

    await db
      .prepare(
        `INSERT INTO users (
           user_id, email, display_name, password_hash, roles_json, status, created_at, updated_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        "user-legacy-v6",
        "legacy@memit.test",
        "Legacy User",
        "hash-abc",
        '["admin"]',
        "active",
        "2026-01-01T00:00:00Z",
        "2026-01-01T00:00:00Z",
      )
      .run();

    const version = await ensureD1Migrations(db);
    expect(version).toBe(LATEST_SCHEMA_VERSION);

    const user = await db
      .prepare("SELECT user_id, email, email_verified FROM users WHERE user_id = ?")
      .bind("user-legacy-v6")
      .first<{ user_id: string; email: string; email_verified: number }>();
    expect(user).toEqual({
      user_id: "user-legacy-v6",
      email: "legacy@memit.test",
      email_verified: 1,
    });
  });

  it("upgrades from v8 with existing site_settings to v12", async () => {
    const { WIKI_DB: db } = getTestEnv();
    await wipeDatabase(db);
    await applyRealMigrationsUpTo(db, 8);

    await db
      .prepare(
        "INSERT INTO site_settings (setting_key, setting_value, updated_at) VALUES (?, ?, ?)",
      )
      .bind("llm_model", "gpt-4o-mini", "2026-06-01T00:00:00Z")
      .run();

    const version = await ensureD1Migrations(db);
    expect(version).toBe(LATEST_SCHEMA_VERSION);

    const setting = await db
      .prepare("SELECT setting_value FROM site_settings WHERE setting_key = ?")
      .bind("llm_model")
      .first<{ setting_value: string }>();
    expect(setting?.setting_value).toBe("gpt-4o-mini");

    const tables = await listTables(db);
    expect(tables.has("oauth_clients")).toBe(true);
    expect(tables.has("oauth_codes")).toBe(true);
    expect(tables.has("page_scores")).toBe(true);
    expect((await listColumns(db, "assets")).has("uploaded_by")).toBe(true);
  });

  it("upgrades from v10, backfilling quality_score = -1 on legacy revisions and adding assets.uploaded_by", async () => {
    const { WIKI_DB: db } = getTestEnv();
    await wipeDatabase(db);
    await applyRealMigrationsUpTo(db, 10);

    await db
      .prepare(
        `INSERT INTO pages (
           page_id, current_revision, title, page_kind, policy_ref,
           read_restricted, created_at, updated_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        "page-v10",
        2,
        "V10 Page",
        '["guide"]',
        "policy-public-read-default",
        0,
        "2026-06-01T00:00:00Z",
        "2026-06-02T00:00:00Z",
      )
      .run();

    await db
      .prepare(
        `INSERT INTO page_revisions (
           page_id, revision, schema_version, recorded_at, actor_id,
           policy_ref, change_note, update_reason, review_by, payload_json, created_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        "page-v10",
        1,
        1,
        "2026-06-01T00:00:00Z",
        "admin-1",
        "policy-public-read-default",
        "legacy revision without quality_score",
        "create",
        "2027-01-01",
        JSON.stringify({ page_id: "page-v10", title: "V10 Page" }),
        "2026-06-01T00:00:00Z",
      )
      .run();

    await db
      .prepare(
        `INSERT INTO page_revisions (
           page_id, revision, schema_version, recorded_at, actor_id,
           policy_ref, change_note, update_reason, review_by, payload_json, created_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        "page-v10",
        2,
        1,
        "2026-06-02T00:00:00Z",
        "admin-1",
        "policy-public-read-default",
        "already scored revision",
        "update",
        "2027-01-01",
        JSON.stringify({ page_id: "page-v10", title: "V10 Page", quality_score: 88 }),
        "2026-06-02T00:00:00Z",
      )
      .run();

    await db
      .prepare(
        `INSERT INTO assets (
           asset_id, sha256, blob_key, media_type, filename, size_bytes, source_email_id, created_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        "asset-v10",
        "deadbeef",
        "assets/deadbeef",
        "application/pdf",
        "manual.pdf",
        1024,
        null,
        "2026-06-01T00:00:00Z",
      )
      .run();

    const version = await ensureD1Migrations(db);
    expect(version).toBe(LATEST_SCHEMA_VERSION);

    const rev1 = await db
      .prepare("SELECT payload_json FROM page_revisions WHERE page_id = ? AND revision = 1")
      .bind("page-v10")
      .first<{ payload_json: string }>();
    const rev2 = await db
      .prepare("SELECT payload_json FROM page_revisions WHERE page_id = ? AND revision = 2")
      .bind("page-v10")
      .first<{ payload_json: string }>();
    expect(JSON.parse(rev1!.payload_json).quality_score).toBe(-1);
    expect(JSON.parse(rev2!.payload_json).quality_score).toBe(88);

    const asset = await db
      .prepare("SELECT asset_id, filename, uploaded_by FROM assets WHERE asset_id = ?")
      .bind("asset-v10")
      .first<{ asset_id: string; filename: string; uploaded_by: string | null }>();
    expect(asset).toEqual({
      asset_id: "asset-v10",
      filename: "manual.pdf",
      uploaded_by: null,
    });
  });

  it("handles an externally migrated v12 database without schema_migrations idempotently and preserves data", async () => {
    const { WIKI_DB: db } = getTestEnv();
    await wipeDatabase(db);
    await applyRealMigrationsUpTo(db, 12);

    await db
      .prepare(
        `INSERT INTO users (
           user_id, email, display_name, password_hash, roles_json, status, email_verified, created_at, updated_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        "user-unverified-v12",
        "unverified@memit.test",
        "Unverified User",
        "hash-xyz",
        '["editor"]',
        "active",
        0,
        "2026-12-01T00:00:00Z",
        "2026-12-01T00:00:00Z",
      )
      .run();

    await db
      .prepare(
        `INSERT INTO assets (
           asset_id, sha256, blob_key, media_type, filename, size_bytes, source_email_id, uploaded_by, created_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        "asset-v12",
        "cafebabe",
        "assets/cafebabe",
        "image/png",
        "diagram.png",
        2048,
        null,
        "user-unverified-v12",
        "2026-12-01T00:00:00Z",
      )
      .run();

    const version = await ensureD1Migrations(db);
    expect(version).toBe(LATEST_SCHEMA_VERSION);

    const user = await db
      .prepare("SELECT email_verified FROM users WHERE user_id = ?")
      .bind("user-unverified-v12")
      .first<{ email_verified: number }>();
    expect(user?.email_verified).toBe(0);

    const asset = await db
      .prepare("SELECT uploaded_by FROM assets WHERE asset_id = ?")
      .bind("asset-v12")
      .first<{ uploaded_by: string | null }>();
    expect(asset?.uploaded_by).toBe("user-unverified-v12");
    expect(await listAppliedVersions(db)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
  });

  it("never downgrades when schema_migrations already records a newer version (e.g. 99)", async () => {
    const { WIKI_DB: db } = getTestEnv();
    await wipeDatabase(db);
    await ensureD1Migrations(db);

    await db
      .prepare("INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)")
      .bind(99, "0099_future_schema", "2027-01-01T00:00:00Z")
      .run();

    resetSchemaMigrationCache();
    const version = await ensureD1Migrations(db);
    expect(version).toBe(99);

    const maxRow = await db
      .prepare("SELECT MAX(version) AS max_version FROM schema_migrations")
      .first<{ max_version: number }>();
    expect(maxRow?.max_version).toBe(99);
  });

  it("performs at most 1 D1 read on cold start when up to date, 0 on warm calls, and 0 on static routes", async () => {
    const { WIKI_DB: db } = getTestEnv();
    await wipeDatabase(db);
    await ensureD1Migrations(db);

    resetSchemaMigrationCache();

    let d1Calls = 0;
    const countingDb = new Proxy(db, {
      get(target, prop, receiver) {
        if (prop === "prepare" || prop === "batch") {
          return (...args: unknown[]) => {
            d1Calls += 1;
            const fn = Reflect.get(target, prop, target) as (...a: unknown[]) => unknown;
            return fn.apply(target, args);
          };
        }
        const value = Reflect.get(target, prop, receiver);
        return typeof value === "function" ? value.bind(target) : value;
      },
    }) as D1Database;

    expect(await ensureD1Migrations(countingDb)).toBe(LATEST_SCHEMA_VERSION);
    expect(d1Calls).toBe(1);

    expect(await ensureD1Migrations(countingDb)).toBe(LATEST_SCHEMA_VERSION);
    expect(d1Calls).toBe(1);

    resetSchemaMigrationCache();
    let d1FailCalls = 0;
    const quotaError = new Error("D1_ERROR: exceeded free tier quota");
    const failingDb = {
      prepare() {
        d1FailCalls += 1;
        throw quotaError;
      },
      batch() {
        d1FailCalls += 1;
        return Promise.reject(quotaError);
      },
    } as unknown as D1Database;

    const app = createWorkerApp({ WIKI_DB: failingDb });
    for (const path of [
      "/",
      "/v1/health",
      "/icon.png",
      "/download/skill.zip",
      "/download/install_skill.py",
    ]) {
      const res = await app.request(`https://memit.motofans.club${path}`, {
        headers: path === "/" ? { Accept: "text/html" } : undefined,
      });
      expect(res.status, `expected 200 for ${path}`).toBe(200);
    }
    expect(d1FailCalls).toBe(0);
  });

  it("deduplicates concurrent cold-start calls and recovers after transient D1 errors", async () => {
    const { WIKI_DB: db } = getTestEnv();
    await wipeDatabase(db);

    const failingDb = {
      prepare() {
        throw new Error("D1_ERROR: transient network hiccup");
      },
    } as unknown as D1Database;

    await expect(ensureD1Migrations(failingDb)).rejects.toThrow("transient network hiccup");

    const results = await Promise.all([
      ensureD1Migrations(db),
      ensureD1Migrations(db),
      ensureD1Migrations(db),
    ]);
    expect(results).toEqual([
      LATEST_SCHEMA_VERSION,
      LATEST_SCHEMA_VERSION,
      LATEST_SCHEMA_VERSION,
    ]);
    expect(await listAppliedVersions(db)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
  });
});
