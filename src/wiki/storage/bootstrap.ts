/**
 * D1 schema bootstrap entry points.
 *
 * Delegates directly to the authoritative forward-only migration engine
 * in `./migrations` so there is a single source of truth for schema state.
 */

import { ensureD1Migrations } from "./migrations";

export {
  APP_MIGRATIONS,
  LATEST_SCHEMA_VERSION,
  ensureD1Migrations,
  resetSchemaMigrationCache,
  type AppMigration,
} from "./migrations";

export async function ensureD1Schema(db: D1Database): Promise<void> {
  await ensureD1Migrations(db);
}

export async function ensureD1OAuthSchema(db: D1Database): Promise<void> {
  await ensureD1Migrations(db);
}

export async function ensureD1PageScoresSchema(db: D1Database): Promise<void> {
  await ensureD1Migrations(db);
}

export async function ensureD1AssetUploaderColumn(db: D1Database): Promise<void> {
  await ensureD1Migrations(db);
}
