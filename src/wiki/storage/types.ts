/**
 * Shared domain records, interfaces, and FTS5 helpers for Memit D1 persistence.
 */

import type { AccessRule } from "../auth/policy";
import { FIELD_REGISTRY, type PageKind, iterAllBlocks } from "../contract";

export type ReviewStatus = "approved" | "rejected" | "unavailable";
export type PendingEmailStatus = "pending" | "claimed" | "submitted" | "cleared";
export type UserStatus = "active" | "disabled";
export type TokenKind = "mcp" | "session";

export class VersionConflictError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "VersionConflictError";
  }
}

export class DuplicateEmailError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "DuplicateEmailError";
  }
}

export interface StoredPageState {
  readonly page_id: string;
  readonly current_revision: number;
  readonly title: string;
  readonly page_kind: readonly PageKind[];
  readonly policy_ref: string;
  readonly read_restricted: boolean;
  readonly locked_by: string | null;
  readonly locked_at: string | null;
  readonly deleted_at: string | null;
  readonly created_at: string;
  readonly updated_at: string;
  readonly latest_payload: Record<string, unknown>;
  readonly retired_block_ids: ReadonlySet<string>;
}

export interface ReviewLogEntry {
  readonly review_id: string;
  readonly page_id: string;
  readonly revision: number;
  readonly actor_id: string;
  readonly status: ReviewStatus;
  readonly model: string;
  readonly latency_ms: number;
  readonly prompt_tokens: number;
  readonly completion_tokens: number;
  readonly issues: readonly Record<string, string>[];
  readonly created_at: string;
}

export interface StoredAsset {
  readonly asset_id: string;
  readonly sha256: string;
  readonly blob_key: string;
  readonly media_type: string;
  readonly filename: string;
  readonly size_bytes: number;
  readonly source_email_id: string | null;
  readonly uploaded_by?: string | null;
  readonly created_at: string;
}

export interface PendingEmailRecord {
  readonly email_id: string;
  readonly message_id: string;
  readonly sender: string;
  readonly recipient: string;
  readonly subject: string;
  readonly received_at: string;
  readonly raw_asset_id: string;
  readonly text_body: string;
  readonly attachments: readonly Record<string, unknown>[];
  readonly status: PendingEmailStatus;
  readonly claimed_by: string | null;
  readonly claimed_at: string | null;
  readonly submitted_page_id: string | null;
  readonly submitted_revision: number | null;
  readonly idempotency_key: string | null;
  readonly cleared_at: string | null;
}

export interface IdempotencyRecord {
  readonly idempotency_key: string;
  readonly page_id: string;
  readonly revision: number;
  readonly actor_id: string;
  readonly created_at: string;
}

export interface MaintenanceRunRecord {
  readonly run_id: string;
  readonly trigger_source: string;
  readonly as_of_date: string;
  readonly scanned_page_count: number;
  readonly past_review_by_count: number;
  readonly broken_inclusion_count: number;
  readonly isolated_page_count: number;
  readonly report: Record<string, unknown>;
  readonly created_at: string;
}

export interface PageSummary {
  readonly page_id: string;
  readonly policy_ref: string;
  readonly read_restricted: boolean;
  readonly title: string;
  readonly current_revision: number;
  readonly summary: string;
  readonly page_kind: readonly PageKind[];
  readonly symptoms_text: string;
  readonly phrases_text: string;
  readonly review_by: string;
  readonly tags: readonly string[];
}

export interface UserRecord {
  readonly user_id: string;
  readonly email: string;
  readonly display_name: string;
  readonly password_hash: string | null;
  readonly roles: ReadonlySet<string>;
  readonly status: UserStatus;
  readonly email_verified: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface UserTokenRecord {
  readonly token_id: string;
  readonly user_id: string;
  readonly name: string;
  readonly token_kind: TokenKind;
  readonly token_prefix: string;
  readonly token_hash: string;
  readonly expires_at: string | null;
  readonly last_used_at: string | null;
  readonly revoked_at: string | null;
  readonly created_at: string;
}

export interface OAuthClientRecord {
  readonly client_id: string;
  readonly owner_user_id: string | null;
  readonly client_name: string;
  readonly client_secret_prefix: string;
  readonly client_secret_hash: string;
  readonly redirect_uris_text: string;
  readonly revoked_at: string | null;
  readonly created_at: string;
}

export interface OAuthCodeRecord {
  readonly code_hash: string;
  readonly client_id: string;
  readonly user_id: string;
  readonly redirect_uri: string;
  readonly scope: string;
  readonly code_challenge: string;
  readonly code_challenge_method: string;
  readonly expires_at: string;
  readonly used_at: string | null;
  readonly created_at: string;
}

export interface WikiStorage {
  getPageState(pageId: string): Promise<StoredPageState | null>;
  getRevision(pageId: string, revision: number): Promise<Record<string, unknown> | null>;
  listRevisions(pageId: string): Promise<Record<string, unknown>[]>;
  saveVersion(
    page: Record<string, unknown>,
    baseRevision: number | null,
    readRestricted: boolean,
    newlyRetiredBlockIds: ReadonlySet<string>,
    savedAt: string,
    authorRule?: AccessRule | null,
  ): Promise<StoredPageState>;
  setLock(pageId: string, lockedBy: string | null, lockedAt: string | null): Promise<boolean>;
  softDelete(pageId: string, deletedAt: string): Promise<boolean>;
  listAccessRules(): Promise<AccessRule[]>;
  upsertAccessRule(rule: AccessRule, updatedAt: string): Promise<void>;
  deleteAccessRule(ruleId: string): Promise<boolean>;
  recordReviewLog(entry: ReviewLogEntry): Promise<void>;
  listReviewLogs(pageId: string): Promise<ReviewLogEntry[]>;
}

export interface EmailAssetStore {
  saveAsset(asset: StoredAsset): Promise<StoredAsset>;
  getAsset(assetId: string): Promise<StoredAsset | null>;
  getAssetBySha256(sha256: string): Promise<StoredAsset | null>;
  listExpiredDirectAssets(cutoffIso: string, limit?: number): Promise<StoredAsset[]>;
  countAssetsByBlobKey(blobKey: string): Promise<number>;
  deleteAsset(assetId: string): Promise<boolean>;
  savePendingEmail(record: PendingEmailRecord): Promise<PendingEmailRecord>;
  getPendingEmail(emailId: string): Promise<PendingEmailRecord | null>;
  listPendingEmails(includeCleared: boolean): Promise<PendingEmailRecord[]>;
  claimPendingEmail(emailId: string, actorId: string, claimedAt: string): Promise<PendingEmailRecord | null>;
  markPendingSubmitted(
    emailId: string,
    pageId: string,
    revision: number,
    idempotencyKey: string,
  ): Promise<void>;
  markPendingCleared(emailId: string, clearedAt: string): Promise<void>;
  getIdempotencyRecord(idempotencyKey: string): Promise<IdempotencyRecord | null>;
  recordIdempotency(record: IdempotencyRecord): Promise<void>;
}

export interface QueryStore {
  listActivePages(): Promise<StoredPageState[]>;
  listActivePageSummaries(): Promise<PageSummary[]>;
  listActivePageRelations(): Promise<[string, string, string][]>;
  searchActivePagesFts(rawQuery: string, limit: number): Promise<StoredPageState[]>;
  findActivePagesByTags(
    tags: readonly string[],
    matchMode: "all" | "any",
    limit: number,
  ): Promise<StoredPageState[]>;
  findActivePagesBySource(
    sourceRef: string,
    locatorPrefix: string | null,
    limit: number,
  ): Promise<StoredPageState[]>;
  recordMaintenanceRun(record: MaintenanceRunRecord): Promise<void>;
  listMaintenanceRuns(limit: number): Promise<MaintenanceRunRecord[]>;
}

export interface UserStore {
  countUsers(): Promise<number>;
  getUserById(userId: string): Promise<UserRecord | null>;
  getUserByEmail(email: string): Promise<UserRecord | null>;
  createUser(user: UserRecord): Promise<UserRecord>;
  createInitialAdminUser(user: UserRecord): Promise<UserRecord | null>;
  updateUser(
    userId: string,
    displayName: string,
    roles: ReadonlySet<string>,
    status: UserStatus,
    passwordHash: string | null,
    updatedAt: string,
  ): Promise<UserRecord | null>;
  markEmailVerified(userId: string): Promise<boolean>;
  listUsers(limit: number): Promise<UserRecord[]>;
  createToken(token: UserTokenRecord): Promise<UserTokenRecord>;
  getTokenAndUserByHash(tokenHash: string): Promise<[UserTokenRecord, UserRecord] | null>;
  touchTokenLastUsed(tokenId: string, usedAt: string): Promise<void>;
  listTokensForUser(userId: string, includeRevoked: boolean): Promise<UserTokenRecord[]>;
  revokeToken(tokenId: string, ownerUserId: string | null, revokedAt: string): Promise<boolean>;
  revokeTokensForUser(
    userId: string,
    tokenKind: TokenKind | null,
    revokedAt: string,
  ): Promise<number>;
  purgeExpiredTokens(nowIso: string): Promise<number>;
  createOAuthClient(client: OAuthClientRecord): Promise<OAuthClientRecord>;
  getOAuthClient(clientId: string): Promise<OAuthClientRecord | null>;
  listOAuthClientsForUser(ownerUserId: string, includeRevoked: boolean): Promise<OAuthClientRecord[]>;
  revokeOAuthClient(
    clientId: string,
    ownerUserId: string | null,
    revokedAt: string,
  ): Promise<boolean>;
  createOAuthCode(code: OAuthCodeRecord): Promise<OAuthCodeRecord>;
  consumeOAuthCode(codeHash: string, nowIso: string): Promise<OAuthCodeRecord | null>;
}

export function buildFtsRow(
  page: Record<string, unknown>,
): [string, string, string, string, string, string, string, string, string, string] {
  const blockChunks = iterAllBlocks(page)
    .filter((b) => b.kind === "text" || b.kind === "code")
    .map((b) => String(b.text ?? b.code ?? ""));

  const extraCited: string[] = [];
  for (const spec of FIELD_REGISTRY) {
    if (spec.name === "symptoms") continue;
    if (spec.kind === "cited_str") {
      extraCited.push(String(page[spec.name] ?? ""));
    } else if (
      spec.kind === "cited_list" ||
      spec.kind === "anchored_step_list" ||
      spec.kind === "verification_list" ||
      spec.kind === "claim_list"
    ) {
      const arr = page[spec.name];
      if (Array.isArray(arr)) {
        for (const item of arr) extraCited.push(String(item));
      }
    }
  }
  const bodyText = [...blockChunks, ...extraCited].filter((c) => c.length > 0).join(" ");
  const phrases = Array.isArray(page.search_phrases)
    ? page.search_phrases.map(String).join(" ")
    : "";
  const symptoms = Array.isArray(page.symptoms) ? page.symptoms.map(String).join(" ") : "";
  const tags = Array.isArray(page.tags) ? page.tags.map(String).join(" ") : "";

  return [
    String(page.page_id),
    String(page.title),
    String(page.summary),
    "",
    "",
    phrases,
    symptoms,
    "",
    tags,
    bodyText,
  ];
}

const FTS_TERM_RE = /[A-Za-z0-9_]+|[\u4e00-\u9fff]+/g;
const CJK_RUN_RE = /^[\u4e00-\u9fff]+$/;

export function buildSafeFtsQuery(rawQuery: string): string | null {
  const matches = rawQuery.trim().match(FTS_TERM_RE);
  if (!matches || matches.length === 0) return null;
  const expanded: string[] = [];
  for (const term of matches) {
    expanded.push(term);
    if (CJK_RUN_RE.test(term) && term.length >= 2) {
      for (let i = 0; i < term.length - 1; i++) {
        expanded.push(term.slice(i, i + 2));
      }
    }
  }
  const deduped = [...new Set(expanded)].slice(0, 12);
  return deduped.map((term) => `"${term}"*`).join(" OR ");
}
