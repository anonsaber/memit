/**
 * Cloudflare D1 implementations of WikiStorage, EmailAssetStore, and QueryStore.
 * Compatible with migrations/0001..0012 via the forward-only migration engine.
 */

import { type AccessRule, deserializeRule, serializeRule } from "../auth/policy";
import { ensureD1Migrations } from "./migrations";
import {
  UPDATE_REASON_ALIASES,
  extractAllRelations,
  iterAllBlocks,
  normalizeContractEnums,
  normalizePageKinds,
} from "../contract";
import {
  type EmailAssetStore,
  type IdempotencyRecord,
  type MaintenanceRunRecord,
  type PageSummary,
  type PendingEmailRecord,
  type PendingEmailStatus,
  type QueryStore,
  type ReviewLogEntry,
  type ReviewStatus,
  type StoredAsset,
  type StoredPageState,
  VersionConflictError,
  type WikiStorage,
  buildFtsRow,
  buildSafeFtsQuery,
} from "./types";

const MAX_BINDS_PER_STATEMENT = 100;

function chunks<T>(items: readonly T[], size: number): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < items.length; i += size) {
    out.push(items.slice(i, i + size));
  }
  return out;
}

function stableJson(val: unknown): string {
  if (val === null || typeof val !== "object") return JSON.stringify(val);
  if (Array.isArray(val)) return `[${val.map(stableJson).join(",")}]`;
  const obj = val as Record<string, unknown>;
  const keys = Object.keys(obj).sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}:${stableJson(obj[k])}`).join(",")}}`;
}

function retiredIdsFromCsv(raw: unknown): Set<string> {
  if (raw === null || raw === undefined || raw === "") return new Set();
  return new Set(String(raw).split("\x1f").filter(Boolean));
}

function splitTagsCsv(raw: unknown): string[] {
  if (raw === null || raw === undefined || raw === "") return [];
  return String(raw).split("\x1f").filter(Boolean);
}

function stateFromPageRow(
  row: Record<string, unknown>,
  payload: Record<string, unknown>,
  retiredOverride?: ReadonlySet<string>,
): StoredPageState {
  return {
    page_id: String(row.page_id),
    current_revision: Number(row.current_revision),
    title: String(row.title),
    page_kind: normalizePageKinds(payload.page_kind ?? row.page_kind),
    policy_ref: String(row.policy_ref),
    read_restricted: Boolean(row.read_restricted),
    locked_by: row.locked_by != null ? String(row.locked_by) : null,
    locked_at: row.locked_at != null ? String(row.locked_at) : null,
    deleted_at: row.deleted_at != null ? String(row.deleted_at) : null,
    created_at: String(row.created_at),
    updated_at: String(row.updated_at),
    latest_payload: normalizeContractEnums(payload),
    retired_block_ids: retiredOverride ?? retiredIdsFromCsv(row.retired_ids),
  };
}

function extractChanges(res: D1Result<unknown> | undefined): number {
  return Number(res?.meta?.changes ?? 0);
}

export class D1WikiStorage implements WikiStorage {
  constructor(private readonly db: D1Database) {}

  async getPageState(pageId: string): Promise<StoredPageState | null> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare(
        `SELECT p.*, r.payload_json,
                GROUP_CONCAT(rb.block_id, CHAR(31)) AS retired_ids
         FROM pages p
         JOIN page_revisions r
           ON r.page_id = p.page_id AND r.revision = p.current_revision
         LEFT JOIN retired_block_ids rb ON rb.page_id = p.page_id
         WHERE p.page_id = ?
         GROUP BY p.page_id`,
      )
      .bind(pageId)
      .first<Record<string, unknown>>();
    if (!row) return null;
    if (row.payload_json == null) {
      throw new Error(
        `Data integrity error: missing revision ${String(row.current_revision)} for '${pageId}'`,
      );
    }
    const payload = JSON.parse(String(row.payload_json)) as Record<string, unknown>;
    return stateFromPageRow(row, payload);
  }

  async getRevision(pageId: string, revision: number): Promise<Record<string, unknown> | null> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare("SELECT payload_json FROM page_revisions WHERE page_id = ? AND revision = ?")
      .bind(pageId, revision)
      .first<{ payload_json: string }>();
    if (!row) return null;
    return normalizeContractEnums(
      JSON.parse(row.payload_json) as Record<string, unknown>,
    );
  }

  async listRevisions(pageId: string): Promise<Record<string, unknown>[]> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare(
        `SELECT page_id, revision, schema_version, recorded_at, actor_id,
                policy_ref, change_note, update_reason, review_by, created_at
         FROM page_revisions
         WHERE page_id = ?
         ORDER BY revision ASC`,
      )
      .bind(pageId)
      .all<Record<string, unknown>>();
    return (res.results ?? []).map((row) =>
      typeof row.update_reason === "string" && row.update_reason in UPDATE_REASON_ALIASES
        ? { ...row, update_reason: UPDATE_REASON_ALIASES[row.update_reason] }
        : row,
    );
  }

  async saveVersion(
    page: Record<string, unknown>,
    baseRevision: number | null,
    readRestricted: boolean,
    newlyRetiredBlockIds: ReadonlySet<string>,
    savedAt: string,
    authorRule: AccessRule | null = null,
  ): Promise<StoredPageState> {
    await ensureD1Migrations(this.db);
    const pageId = String(page.page_id);
    const revision = Number(page.revision);
    const payloadJson = stableJson(page);
    const statements: D1PreparedStatement[] = [];

    if (baseRevision !== null) {
      statements.push(
        this.db
          .prepare(
            `UPDATE pages
             SET current_revision = ?, title = ?, page_kind = ?, policy_ref = ?,
                 read_restricted = ?, updated_at = ?
             WHERE page_id = ? AND current_revision = ? AND deleted_at IS NULL AND locked_by IS NULL`,
          )
          .bind(
            revision,
            String(page.title),
            JSON.stringify(normalizePageKinds(page.page_kind)),
            String(page.policy_ref),
            readRestricted ? 1 : 0,
            savedAt,
            pageId,
            baseRevision,
          ),
        this.db
          .prepare(
            `INSERT INTO page_revisions (
               page_id, revision, schema_version, recorded_at, actor_id,
               policy_ref, change_note, update_reason, review_by, payload_json, created_at
             ) VALUES (
               (SELECT CASE WHEN changes() = 1 THEN ? ELSE NULL END),
               ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
             )`,
          )
          .bind(
            pageId,
            revision,
            Number(page.schema_version),
            String(page.recorded_at),
            String(page.actor_id),
            String(page.policy_ref),
            String(page.change_note),
            String(page.update_reason),
            String(page.review_by),
            payloadJson,
            savedAt,
          ),
      );
    } else {
      statements.push(
        this.db
          .prepare(
            `INSERT INTO pages (
               page_id, current_revision, title, page_kind, policy_ref,
               read_restricted, locked_by, locked_at, deleted_at,
               created_at, updated_at
             ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)`,
          )
          .bind(
            pageId,
            revision,
            String(page.title),
            JSON.stringify(normalizePageKinds(page.page_kind)),
            String(page.policy_ref),
            readRestricted ? 1 : 0,
            savedAt,
            savedAt,
          ),
        this.db
          .prepare(
            `INSERT INTO page_revisions (
               page_id, revision, schema_version, recorded_at, actor_id,
               policy_ref, change_note, update_reason, review_by, payload_json, created_at
             ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
          )
          .bind(
            pageId,
            revision,
            Number(page.schema_version),
            String(page.recorded_at),
            String(page.actor_id),
            String(page.policy_ref),
            String(page.change_note),
            String(page.update_reason),
            String(page.review_by),
            payloadJson,
            savedAt,
          ),
      );
    }

    const blocks = iterAllBlocks(page);
    for (const chunk of chunks(blocks, Math.floor(MAX_BINDS_PER_STATEMENT / 6))) {
      const values = chunk.map(() => "(?, ?, ?, ?, ?, ?)").join(", ");
      const params: unknown[] = [];
      for (const blk of chunk) {
        params.push(
          pageId,
          revision,
          String(blk.id),
          String(blk.kind),
          Number(blk.position),
          stableJson(blk),
        );
      }
      statements.push(
        this.db
          .prepare(
            `INSERT INTO page_blocks (page_id, revision, block_id, kind, position, block_json) VALUES ${values}`,
          )
          .bind(...params),
      );
    }

    const relations = extractAllRelations(page);
    for (const chunk of chunks(relations, Math.floor((MAX_BINDS_PER_STATEMENT - 1) / 4))) {
      const values = chunk.map(() => "(?, ?, ?, ?)").join(", ");
      const params: unknown[] = [];
      for (const [relType, targetPageId] of chunk) {
        params.push(pageId, revision, relType, targetPageId);
      }
      statements.push(
        this.db
          .prepare(
            `INSERT INTO page_relations (from_page_id, revision, relation_type, to_page_id) VALUES ${values}`,
          )
          .bind(...params),
      );
    }

    const retired = [...newlyRetiredBlockIds].sort();
    for (const chunk of chunks(retired, Math.floor(MAX_BINDS_PER_STATEMENT / 3))) {
      const values = chunk.map(() => "(?, ?, ?)").join(", ");
      const params: unknown[] = [];
      for (const retiredId of chunk) {
        params.push(pageId, retiredId, revision);
      }
      statements.push(
        this.db
          .prepare(
            `INSERT OR IGNORE INTO retired_block_ids (page_id, block_id, removed_in_revision) VALUES ${values}`,
          )
          .bind(...params),
      );
    }

    statements.push(this.db.prepare("DELETE FROM page_tags WHERE page_id = ?").bind(pageId));
    const tags = Array.isArray(page.tags) ? page.tags.map(String) : [];
    for (const chunk of chunks(tags, Math.floor(MAX_BINDS_PER_STATEMENT / 3))) {
      const values = chunk.map(() => "(?, ?, ?)").join(", ");
      const params: unknown[] = [];
      for (const tag of chunk) params.push(pageId, tag, savedAt);
      statements.push(
        this.db
          .prepare(`INSERT OR IGNORE INTO page_tags (page_id, tag, updated_at) VALUES ${values}`)
          .bind(...params),
      );
    }

    statements.push(this.db.prepare("DELETE FROM page_sources WHERE page_id = ?").bind(pageId));
    const sources = Array.isArray(page.sources)
      ? (page.sources as Record<string, unknown>[])
      : [];
    for (const chunk of chunks(sources, Math.floor(MAX_BINDS_PER_STATEMENT / 6))) {
      const values = chunk.map(() => "(?, ?, ?, ?, ?, ?)").join(", ");
      const params: unknown[] = [];
      for (const src of chunk) {
        params.push(
          pageId,
          String(src.id),
          String(src.kind),
          String(src.ref),
          String(src.locator),
          savedAt,
        );
      }
      statements.push(
        this.db
          .prepare(
            `INSERT OR REPLACE INTO page_sources (page_id, source_id, source_kind, source_ref, source_locator, updated_at) VALUES ${values}`,
          )
          .bind(...params),
      );
    }

    statements.push(this.db.prepare("DELETE FROM pages_fts WHERE page_id = ?").bind(pageId));
    statements.push(
      this.db
        .prepare(
          `INSERT INTO pages_fts (
             page_id, title, summary, purpose, aliases,
             search_phrases, symptoms, error_messages, tags, body_text
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        )
        .bind(...buildFtsRow(page)),
    );

    if (authorRule !== null) {
      const encodedRule = stableJson(serializeRule(authorRule));
      statements.push(
        this.db
          .prepare(
            `INSERT INTO access_rules (rule_id, effect, rule_json, updated_at)
             VALUES (?, ?, ?, ?)
             ON CONFLICT(rule_id) DO UPDATE SET
               effect = excluded.effect,
               rule_json = excluded.rule_json,
               updated_at = excluded.updated_at`,
          )
          .bind(authorRule.rule_id, authorRule.effect, encodedRule, savedAt),
      );
    }

    let batchRes: D1Result<unknown>[];
    try {
      batchRes = await this.db.batch(statements);
    } catch (exc) {
      const errStr = String(exc);
      if (errStr.includes("UNIQUE") || errStr.includes("PRIMARY KEY") || errStr.includes("NOT NULL")) {
        throw new VersionConflictError(
          `Version persistence conflict for '${pageId}' revision ${revision}: ${errStr}`,
        );
      }
      throw exc;
    }

    if (baseRevision !== null && extractChanges(batchRes[0]) !== 1) {
      throw new VersionConflictError(
        `Version persistence conflict for '${pageId}' revision ${revision}.`,
      );
    }

    const row = await this.db
      .prepare(
        `SELECT p.*, GROUP_CONCAT(rb.block_id, CHAR(31)) AS retired_ids
         FROM pages p
         LEFT JOIN retired_block_ids rb ON rb.page_id = p.page_id
         WHERE p.page_id = ?
         GROUP BY p.page_id`,
      )
      .bind(pageId)
      .first<Record<string, unknown>>();
    if (!row) {
      throw new Error(`Failed to reload saved page '${pageId}' from D1`);
    }
    return stateFromPageRow(row, page);
  }

  async setLock(
    pageId: string,
    lockedBy: string | null,
    lockedAt: string | null,
  ): Promise<boolean> {
    await ensureD1Migrations(this.db);
    if (lockedBy !== null) {
      const res = await this.db
        .prepare(
          "UPDATE pages SET locked_by = ?, locked_at = ? WHERE page_id = ? AND deleted_at IS NULL AND (locked_by IS NULL OR locked_by = ?)",
        )
        .bind(lockedBy, lockedAt, pageId, lockedBy)
        .run();
      return extractChanges(res) === 1;
    }
    const res = await this.db
      .prepare(
        "UPDATE pages SET locked_by = ?, locked_at = ? WHERE page_id = ? AND deleted_at IS NULL",
      )
      .bind(lockedBy, lockedAt, pageId)
      .run();
    return extractChanges(res) === 1;
  }

  async softDelete(pageId: string, deletedAt: string): Promise<boolean> {
    await ensureD1Migrations(this.db);
    const results = await this.db.batch([
      this.db
        .prepare(
          "UPDATE pages SET deleted_at = ?, updated_at = ? WHERE page_id = ? AND deleted_at IS NULL",
        )
        .bind(deletedAt, deletedAt, pageId),
      this.db
        .prepare(
          "DELETE FROM page_tags WHERE page_id = ? AND EXISTS (SELECT 1 FROM pages WHERE page_id = ? AND deleted_at IS NOT NULL)",
        )
        .bind(pageId, pageId),
      this.db
        .prepare(
          "DELETE FROM page_sources WHERE page_id = ? AND EXISTS (SELECT 1 FROM pages WHERE page_id = ? AND deleted_at IS NOT NULL)",
        )
        .bind(pageId, pageId),
      this.db
        .prepare(
          "DELETE FROM pages_fts WHERE page_id = ? AND EXISTS (SELECT 1 FROM pages WHERE page_id = ? AND deleted_at IS NOT NULL)",
        )
        .bind(pageId, pageId),
    ]);
    return extractChanges(results[0]) === 1;
  }

  async listAccessRules(): Promise<AccessRule[]> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare("SELECT rule_json FROM access_rules ORDER BY rowid ASC")
      .all<{ rule_json: string }>();
    return (res.results ?? []).map((row) =>
      deserializeRule(JSON.parse(row.rule_json) as Record<string, unknown>),
    );
  }

  async upsertAccessRule(rule: AccessRule, updatedAt: string): Promise<void> {
    await ensureD1Migrations(this.db);
    const encoded = stableJson(serializeRule(rule));
    await this.db
      .prepare(
        `INSERT INTO access_rules (rule_id, effect, rule_json, updated_at)
         VALUES (?, ?, ?, ?)
         ON CONFLICT(rule_id) DO UPDATE SET
           effect = excluded.effect,
           rule_json = excluded.rule_json,
           updated_at = excluded.updated_at`,
      )
      .bind(rule.rule_id, rule.effect, encoded, updatedAt)
      .run();
  }

  async deleteAccessRule(ruleId: string): Promise<boolean> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare("DELETE FROM access_rules WHERE rule_id = ?")
      .bind(ruleId)
      .run();
    return extractChanges(res) === 1;
  }

  async recordReviewLog(entry: ReviewLogEntry): Promise<void> {
    await ensureD1Migrations(this.db);
    await this.db
      .prepare(
        `INSERT INTO review_logs (
           review_id, page_id, revision, actor_id, status, model,
           latency_ms, prompt_tokens, completion_tokens, issues_json, created_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        entry.review_id,
        entry.page_id,
        entry.revision,
        entry.actor_id,
        entry.status,
        entry.model,
        entry.latency_ms,
        entry.prompt_tokens,
        entry.completion_tokens,
        JSON.stringify(entry.issues),
        entry.created_at,
      )
      .run();
  }

  async listReviewLogs(pageId: string): Promise<ReviewLogEntry[]> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare("SELECT * FROM review_logs WHERE page_id = ? ORDER BY created_at ASC")
      .bind(pageId)
      .all<Record<string, unknown>>();
    return (res.results ?? []).map((row) => ({
      review_id: String(row.review_id),
      page_id: String(row.page_id),
      revision: Number(row.revision),
      actor_id: String(row.actor_id),
      status: String(row.status) as ReviewStatus,
      model: String(row.model),
      latency_ms: Number(row.latency_ms),
      prompt_tokens: Number(row.prompt_tokens),
      completion_tokens: Number(row.completion_tokens),
      issues: JSON.parse(String(row.issues_json)) as Record<string, string>[],
      created_at: String(row.created_at),
    }));
  }
}

function rowToAsset(row: Record<string, unknown>): StoredAsset {
  return {
    asset_id: String(row.asset_id),
    sha256: String(row.sha256),
    blob_key: String(row.blob_key),
    media_type: String(row.media_type),
    filename: String(row.filename),
    size_bytes: Number(row.size_bytes),
    source_email_id: row.source_email_id != null ? String(row.source_email_id) : null,
    uploaded_by: row.uploaded_by != null ? String(row.uploaded_by) : null,
    created_at: String(row.created_at),
  };
}

function rowToPending(row: Record<string, unknown>): PendingEmailRecord {
  return {
    email_id: String(row.email_id),
    message_id: String(row.message_id),
    sender: String(row.sender),
    recipient: String(row.recipient),
    subject: String(row.subject),
    received_at: String(row.received_at),
    raw_asset_id: String(row.raw_asset_id),
    text_body: String(row.text_body ?? ""),
    attachments: JSON.parse(String(row.attachments_json ?? "[]")) as Record<string, unknown>[],
    status: String(row.status) as PendingEmailStatus,
    claimed_by: row.claimed_by != null ? String(row.claimed_by) : null,
    claimed_at: row.claimed_at != null ? String(row.claimed_at) : null,
    submitted_page_id: row.submitted_page_id != null ? String(row.submitted_page_id) : null,
    submitted_revision: row.submitted_revision != null ? Number(row.submitted_revision) : null,
    idempotency_key: row.idempotency_key != null ? String(row.idempotency_key) : null,
    cleared_at: row.cleared_at != null ? String(row.cleared_at) : null,
  };
}

export class D1EmailAssetStore implements EmailAssetStore {
  constructor(private readonly db: D1Database) {}

  async saveAsset(asset: StoredAsset): Promise<StoredAsset> {
    await ensureD1Migrations(this.db);
    const existing = await this.db
      .prepare("SELECT * FROM assets WHERE sha256 = ? OR asset_id = ?")
      .bind(asset.sha256, asset.asset_id)
      .first<Record<string, unknown>>();
    if (existing) return rowToAsset(existing);
    const uploadedBy = asset.uploaded_by ?? null;
    try {
      await this.db
        .prepare(
          `INSERT INTO assets (
             asset_id, sha256, blob_key, media_type, filename,
             size_bytes, source_email_id, uploaded_by, created_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        )
        .bind(
          asset.asset_id,
          asset.sha256,
          asset.blob_key,
          asset.media_type,
          asset.filename,
          asset.size_bytes,
          asset.source_email_id,
          uploadedBy,
          asset.created_at,
        )
        .run();
    } catch (exc) {
      const msg = String(exc);
      if (msg.includes("UNIQUE") || msg.includes("PRIMARY KEY")) {
        const retry = await this.db
          .prepare("SELECT * FROM assets WHERE sha256 = ? OR asset_id = ?")
          .bind(asset.sha256, asset.asset_id)
          .first<Record<string, unknown>>();
        if (retry) return rowToAsset(retry);
      }
      throw exc;
    }
    return { ...asset, uploaded_by: uploadedBy };
  }

  async getAsset(assetId: string): Promise<StoredAsset | null> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare("SELECT * FROM assets WHERE asset_id = ?")
      .bind(assetId)
      .first<Record<string, unknown>>();
    return row ? rowToAsset(row) : null;
  }

  async getAssetBySha256(sha256: string): Promise<StoredAsset | null> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare("SELECT * FROM assets WHERE sha256 = ?")
      .bind(sha256)
      .first<Record<string, unknown>>();
    return row ? rowToAsset(row) : null;
  }

  async listExpiredDirectAssets(cutoffIso: string, limit = 100): Promise<StoredAsset[]> {
    await ensureD1Migrations(this.db);
    const bounded = Math.max(1, Math.min(limit, 500));
    const res = await this.db
      .prepare(
        `SELECT * FROM assets
         WHERE source_email_id IS NULL AND created_at < ?
         ORDER BY created_at ASC
         LIMIT ?`,
      )
      .bind(cutoffIso, bounded)
      .all<Record<string, unknown>>();
    return (res.results ?? []).map(rowToAsset);
  }

  async countAssetsByBlobKey(blobKey: string): Promise<number> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare("SELECT COUNT(*) AS cnt FROM assets WHERE blob_key = ?")
      .bind(blobKey)
      .first<{ cnt: number }>();
    return Number(row?.cnt ?? 0);
  }

  async deleteAsset(assetId: string): Promise<boolean> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare("DELETE FROM assets WHERE asset_id = ?")
      .bind(assetId)
      .run();
    return extractChanges(res) === 1;
  }

  async savePendingEmail(record: PendingEmailRecord): Promise<PendingEmailRecord> {
    await ensureD1Migrations(this.db);
    const existing = await this.db
      .prepare("SELECT * FROM pending_emails WHERE message_id = ?")
      .bind(record.message_id)
      .first<Record<string, unknown>>();
    if (existing) return rowToPending(existing);
    try {
      await this.db
        .prepare(
          `INSERT INTO pending_emails (
             email_id, message_id, sender, recipient, subject, received_at,
             raw_asset_id, text_body, attachments_json, status,
             claimed_by, claimed_at, submitted_page_id, submitted_revision,
             idempotency_key, cleared_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        )
        .bind(
          record.email_id,
          record.message_id,
          record.sender,
          record.recipient,
          record.subject,
          record.received_at,
          record.raw_asset_id,
          record.text_body,
          JSON.stringify(record.attachments),
          record.status,
          record.claimed_by,
          record.claimed_at,
          record.submitted_page_id,
          record.submitted_revision,
          record.idempotency_key,
          record.cleared_at,
        )
        .run();
    } catch (exc) {
      const msg = String(exc);
      if (msg.includes("UNIQUE") || msg.includes("PRIMARY KEY")) {
        const retry = await this.db
          .prepare("SELECT * FROM pending_emails WHERE message_id = ?")
          .bind(record.message_id)
          .first<Record<string, unknown>>();
        if (retry) return rowToPending(retry);
      }
      throw exc;
    }
    return record;
  }

  async getPendingEmail(emailId: string): Promise<PendingEmailRecord | null> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare("SELECT * FROM pending_emails WHERE email_id = ?")
      .bind(emailId)
      .first<Record<string, unknown>>();
    return row ? rowToPending(row) : null;
  }

  async listPendingEmails(includeCleared: boolean): Promise<PendingEmailRecord[]> {
    await ensureD1Migrations(this.db);
    const sql = includeCleared
      ? "SELECT * FROM pending_emails ORDER BY received_at ASC"
      : "SELECT * FROM pending_emails WHERE status != 'cleared' ORDER BY received_at ASC";
    const res = await this.db.prepare(sql).all<Record<string, unknown>>();
    return (res.results ?? []).map(rowToPending);
  }

  async claimPendingEmail(
    emailId: string,
    actorId: string,
    claimedAt: string,
  ): Promise<PendingEmailRecord | null> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare(
        `UPDATE pending_emails
         SET status = 'claimed', claimed_by = ?, claimed_at = ?
         WHERE email_id = ?
           AND status IN ('pending', 'claimed')
           AND (claimed_by IS NULL OR claimed_by = ?)`,
      )
      .bind(actorId, claimedAt, emailId, actorId)
      .run();
    if (extractChanges(res) !== 1) return null;
    return this.getPendingEmail(emailId);
  }

  async markPendingSubmitted(
    emailId: string,
    pageId: string,
    revision: number,
    idempotencyKey: string,
  ): Promise<void> {
    await ensureD1Migrations(this.db);
    await this.db
      .prepare(
        `UPDATE pending_emails
         SET status = 'submitted',
             submitted_page_id = ?,
             submitted_revision = ?,
             idempotency_key = ?
         WHERE email_id = ? AND status != 'cleared'`,
      )
      .bind(pageId, revision, idempotencyKey, emailId)
      .run();
  }

  async markPendingCleared(emailId: string, clearedAt: string): Promise<void> {
    await ensureD1Migrations(this.db);
    await this.db
      .prepare(
        "UPDATE pending_emails SET status = 'cleared', text_body = '', cleared_at = ? WHERE email_id = ?",
      )
      .bind(clearedAt, emailId)
      .run();
  }

  async getIdempotencyRecord(idempotencyKey: string): Promise<IdempotencyRecord | null> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare("SELECT * FROM submission_idempotency WHERE idempotency_key = ?")
      .bind(idempotencyKey)
      .first<Record<string, unknown>>();
    if (!row) return null;
    return {
      idempotency_key: String(row.idempotency_key),
      page_id: String(row.page_id),
      revision: Number(row.revision),
      actor_id: String(row.actor_id),
      created_at: String(row.created_at),
    };
  }

  async recordIdempotency(record: IdempotencyRecord): Promise<void> {
    await ensureD1Migrations(this.db);
    await this.db
      .prepare(
        `INSERT OR IGNORE INTO submission_idempotency (
           idempotency_key, page_id, revision, actor_id, created_at
         ) VALUES (?, ?, ?, ?, ?)`,
      )
      .bind(
        record.idempotency_key,
        record.page_id,
        record.revision,
        record.actor_id,
        record.created_at,
      )
      .run();
  }
}

export class D1QueryStore implements QueryStore {
  constructor(private readonly db: D1Database) {}

  async listActivePages(): Promise<StoredPageState[]> {
    await ensureD1Migrations(this.db);
    const pageRes = await this.db
      .prepare(
        `SELECT p.*, r.payload_json
         FROM pages p
         JOIN page_revisions r
           ON r.page_id = p.page_id AND r.revision = p.current_revision
         WHERE p.deleted_at IS NULL
         ORDER BY p.updated_at DESC`,
      )
      .all<Record<string, unknown>>();
    const pageRows = pageRes.results ?? [];
    if (pageRows.length === 0) return [];

    const retiredRes = await this.db
      .prepare("SELECT page_id, block_id FROM retired_block_ids")
      .all<{ page_id: string; block_id: string }>();
    const retiredByPage = new Map<string, Set<string>>();
    for (const r of retiredRes.results ?? []) {
      let s = retiredByPage.get(r.page_id);
      if (!s) {
        s = new Set();
        retiredByPage.set(r.page_id, s);
      }
      s.add(r.block_id);
    }

    return pageRows.map((row) =>
      stateFromPageRow(
        row,
        JSON.parse(String(row.payload_json)) as Record<string, unknown>,
        retiredByPage.get(String(row.page_id)) ?? new Set(),
      ),
    );
  }

  async listActivePageSummaries(): Promise<PageSummary[]> {
    await ensureD1Migrations(this.db);
    // [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred.
    // Query pages_fts once separately instead of LEFT JOIN pages_fts ON f.page_id = p.page_id,
    // because pages_fts.page_id is UNINDEXED in FTS5 and joining it causes an O(N^2) full scan.
    const [pageRes, ftsRes] = await Promise.all([
      this.db
        .prepare(
          `SELECT p.page_id, p.policy_ref, p.read_restricted,
                  p.page_kind, r.review_by,
                  p.current_revision,
                  GROUP_CONCAT(t.tag, CHAR(31)) AS tags_csv
           FROM pages p
           JOIN page_revisions r
             ON r.page_id = p.page_id AND r.revision = p.current_revision
           LEFT JOIN page_tags t ON t.page_id = p.page_id
           WHERE p.deleted_at IS NULL
           GROUP BY p.page_id
           ORDER BY p.updated_at DESC`,
        )
        .all<Record<string, unknown>>(),
      this.db
        .prepare("SELECT page_id, title, summary, symptoms, search_phrases FROM pages_fts")
        .all<Record<string, unknown>>(),
    ]);

    const ftsByPageId = new Map<string, Record<string, unknown>>();
    for (const ftsRow of ftsRes.results ?? []) {
      const pid = String(ftsRow.page_id ?? "");
      if (pid) {
        ftsByPageId.set(pid, ftsRow);
      }
    }

    return (pageRes.results ?? []).map((row) => {
      const pageId = String(row.page_id);
      const ftsRow = ftsByPageId.get(pageId);
      return {
        page_id: pageId,
        policy_ref: String(row.policy_ref),
        read_restricted: Boolean(row.read_restricted),
        title: String(ftsRow?.title ?? ""),
        current_revision: Number(row.current_revision),
        summary: String(ftsRow?.summary ?? ""),
        page_kind: normalizePageKinds(row.page_kind),
        symptoms_text: String(ftsRow?.symptoms ?? ""),
        phrases_text: String(ftsRow?.search_phrases ?? ""),
        review_by: String(row.review_by ?? ""),
        tags: splitTagsCsv(row.tags_csv),
      };
    });
  }

  async listActivePageRelations(): Promise<[string, string, string][]> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare(
        `SELECT pr.from_page_id, pr.relation_type, pr.to_page_id
         FROM page_relations pr
         JOIN pages p
           ON p.page_id = pr.from_page_id AND p.current_revision = pr.revision
         WHERE p.deleted_at IS NULL
         ORDER BY pr.from_page_id ASC, pr.relation_type ASC, pr.to_page_id ASC`,
      )
      .all<{ from_page_id: string; relation_type: string; to_page_id: string }>();
    return (res.results ?? []).map((r) => [r.from_page_id, r.relation_type, r.to_page_id]);
  }

  async searchActivePagesFts(rawQuery: string, limit: number): Promise<StoredPageState[]> {
    const ftsQuery = buildSafeFtsQuery(rawQuery);
    if (!ftsQuery) return [];
    await ensureD1Migrations(this.db);
    const bounded = Math.max(1, Math.min(limit, 100));
    try {
      const res = await this.db
        .prepare(
          `SELECT p.*, r.payload_json
           FROM pages_fts f
           JOIN pages p ON p.page_id = f.page_id
           JOIN page_revisions r
             ON r.page_id = p.page_id AND r.revision = p.current_revision
           WHERE p.deleted_at IS NULL AND pages_fts MATCH ?
           ORDER BY bm25(pages_fts) ASC
           LIMIT ?`,
        )
        .bind(ftsQuery, bounded)
        .all<Record<string, unknown>>();
      return (res.results ?? []).map((row) =>
        stateFromPageRow(
          row,
          JSON.parse(String(row.payload_json)) as Record<string, unknown>,
          new Set(),
        ),
      );
    } catch {
      return [];
    }
  }

  async findActivePagesByTags(
    tags: readonly string[],
    matchMode: "all" | "any",
    limit: number,
  ): Promise<StoredPageState[]> {
    const cleanTags = [...new Set(tags.map((t) => String(t).trim()).filter(Boolean))].slice(0, 50);
    if (cleanTags.length === 0) return [];
    await ensureD1Migrations(this.db);
    const placeholders = cleanTags.map(() => "?").join(", ");
    const bounded = Math.max(1, Math.min(limit, 200));

    let sql: string;
    let params: unknown[];
    if (matchMode === "all") {
      sql = `SELECT p.*, r.payload_json
             FROM pages p
             JOIN page_revisions r
               ON r.page_id = p.page_id AND r.revision = p.current_revision
             JOIN page_tags t ON t.page_id = p.page_id
             WHERE p.deleted_at IS NULL AND t.tag IN (${placeholders})
             GROUP BY p.page_id
             HAVING COUNT(DISTINCT t.tag) = ?
             ORDER BY p.updated_at DESC
             LIMIT ?`;
      params = [...cleanTags, cleanTags.length, bounded];
    } else {
      sql = `SELECT DISTINCT p.*, r.payload_json
             FROM pages p
             JOIN page_revisions r
               ON r.page_id = p.page_id AND r.revision = p.current_revision
             JOIN page_tags t ON t.page_id = p.page_id
             WHERE p.deleted_at IS NULL AND t.tag IN (${placeholders})
             ORDER BY p.updated_at DESC
             LIMIT ?`;
      params = [...cleanTags, bounded];
    }
    const res = await this.db
      .prepare(sql)
      .bind(...params)
      .all<Record<string, unknown>>();
    return (res.results ?? []).map((row) =>
      stateFromPageRow(
        row,
        JSON.parse(String(row.payload_json)) as Record<string, unknown>,
        new Set(),
      ),
    );
  }

  async findActivePagesBySource(
    sourceRef: string,
    locatorPrefix: string | null,
    limit: number,
  ): Promise<StoredPageState[]> {
    const cleanRef = sourceRef.trim();
    if (!cleanRef) return [];
    await ensureD1Migrations(this.db);
    const bounded = Math.max(1, Math.min(limit, 200));
    const cleanLoc = (locatorPrefix ?? "").trim();

    let res: D1Result<Record<string, unknown>>;
    if (cleanLoc) {
      const escapedLoc = cleanLoc
        .replace(/\\/g, "\\\\")
        .replace(/%/g, "\\%")
        .replace(/_/g, "\\_");
      res = await this.db
        .prepare(
          `SELECT DISTINCT p.*, r.payload_json
           FROM pages p
           JOIN page_revisions r
             ON r.page_id = p.page_id AND r.revision = p.current_revision
           JOIN page_sources s ON s.page_id = p.page_id
           WHERE p.deleted_at IS NULL AND s.source_ref = ? AND s.source_locator LIKE ? ESCAPE '\\'
           ORDER BY p.updated_at DESC
           LIMIT ?`,
        )
        .bind(cleanRef, `${escapedLoc}%`, bounded)
        .all<Record<string, unknown>>();
    } else {
      res = await this.db
        .prepare(
          `SELECT DISTINCT p.*, r.payload_json
           FROM pages p
           JOIN page_revisions r
             ON r.page_id = p.page_id AND r.revision = p.current_revision
           JOIN page_sources s ON s.page_id = p.page_id
           WHERE p.deleted_at IS NULL AND s.source_ref = ?
           ORDER BY p.updated_at DESC
           LIMIT ?`,
        )
        .bind(cleanRef, bounded)
        .all<Record<string, unknown>>();
    }
    return (res.results ?? []).map((row) =>
      stateFromPageRow(
        row,
        JSON.parse(String(row.payload_json)) as Record<string, unknown>,
        new Set(),
      ),
    );
  }

  async recordMaintenanceRun(record: MaintenanceRunRecord): Promise<void> {
    await ensureD1Migrations(this.db);
    await this.db
      .prepare(
        `INSERT INTO maintenance_runs (
           run_id, trigger_source, as_of_date, scanned_page_count,
           past_review_by_count, broken_inclusion_count, isolated_page_count,
           report_json, created_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        record.run_id,
        record.trigger_source,
        record.as_of_date,
        record.scanned_page_count,
        record.past_review_by_count,
        record.broken_inclusion_count,
        record.isolated_page_count,
        JSON.stringify(record.report),
        record.created_at,
      )
      .run();
  }

  async listMaintenanceRuns(limit: number): Promise<MaintenanceRunRecord[]> {
    await ensureD1Migrations(this.db);
    const bounded = Math.max(1, Math.min(limit, 50));
    const res = await this.db
      .prepare("SELECT * FROM maintenance_runs ORDER BY created_at DESC LIMIT ?")
      .bind(bounded)
      .all<Record<string, unknown>>();
    return (res.results ?? []).map((row) => ({
      run_id: String(row.run_id),
      trigger_source: String(row.trigger_source),
      as_of_date: String(row.as_of_date),
      scanned_page_count: Number(row.scanned_page_count),
      past_review_by_count: Number(row.past_review_by_count),
      broken_inclusion_count: Number(row.broken_inclusion_count),
      isolated_page_count: Number(row.isolated_page_count),
      report: JSON.parse(String(row.report_json)) as Record<string, unknown>,
      created_at: String(row.created_at),
    }));
  }
}
