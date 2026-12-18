/**
 * Shared authorized submission and page-lifecycle pipeline for MCP and internal API.
 */

import type { Principal } from "./auth/identity";
import {
  Action,
  type AccessRule,
  type PageAccessContext,
  buildAuthorAccessRule,
  evaluateAccess,
  evaluateVisibilityManagement,
  findPageOwnerActorIds,
  resolvePagePolicyState,
  visibilityChangedByMetadata,
} from "./auth/policy";
import {
  isEmailVerifiedPrincipal,
  randomHex,
  unverifiedEmailMessage,
  utcNowIso,
} from "./auth/users";
import {
  BLOCK_ARRAY_KINDS,
  FIELD_SPECS_BY_NAME,
  extractAllBlockIds,
  iterAllBlocks,
  validatePage,
  normalizeContractEnums,
  validatePageTransition,
} from "./contract";
import { resolvePageInclusions } from "./fragments";
import { type OperationResult, errResult, okResult } from "./operation-result";
import type { ContentReviewer } from "./review";
import { type PageScorer, upsertPageScore } from "./scorer";
import { findSimilarWikiPages, splitSimilarMatches } from "./search-graph";
import {
  type QueryStore,
  type ReviewLogEntry,
  type StoredPageState,
  VersionConflictError,
  type WikiStorage,
} from "./storage/types";
import { type VectorIndex, buildPageEmbeddingText } from "./vector-index";

export type { OperationResult };

export const SIMILAR_PAGE_GUIDANCE =
  "A strongly similar page already exists (see similar_pages). Do not create a " +
  "duplicate under a new page_id. Instead: read_wiki_page the existing page, " +
  "merge in whatever is missing or outdated (fill gaps, correct stale facts), " +
  "and submit the update with page_id set to the existing page and base_revision " +
  "set to its current revision. Only if this is genuinely a different topic, " +
  "resubmit the new page with confirm_new_page=true.";

export const VERSION_CONFLICT_GUIDANCE =
  "The page already exists; this usually means an earlier submission already " +
  "saved. Do not rename page_id and create a duplicate. Instead: read_wiki_page " +
  "the existing page, merge in whatever is missing or outdated, and resubmit " +
  "with base_revision set to the current revision.";

export type SubmissionStatus =
  | "saved"
  | "unauthenticated"
  | "forbidden"
  | "validation_failed"
  | "version_conflict"
  | "similar_page_exists"
  | "page_locked"
  | "page_deleted"
  | "review_rejected"
  | "review_unavailable";

export interface SubmissionResult {
  readonly ok: boolean;
  readonly status: SubmissionStatus;
  readonly httpStatus: number;
  readonly message: string;
  readonly page_id: string | null;
  readonly revision: number | null;
  readonly read_restricted: boolean | null;
  readonly review_by: string | null;
  readonly issues: readonly Record<string, string>[];
  readonly review: Record<string, unknown> | null;
  readonly similar_pages: readonly Record<string, unknown>[];
}

export function submissionResultToDict(res: SubmissionResult): Record<string, unknown> {
  return {
    ok: res.ok,
    status: res.status,
    message: res.message,
    page_id: res.page_id,
    revision: res.revision,
    read_restricted: res.read_restricted,
    review_by: res.review_by,
    issues: [...res.issues],
    review: res.review,
    similar_pages: [...res.similar_pages],
  };
}

function contextFromPayload(
  payload: Record<string, unknown>,
  readRestricted: boolean,
): PageAccessContext {
  const cats = Array.isArray(payload.categories) ? payload.categories.map(String) : [];
  const tags = Array.isArray(payload.tags) ? payload.tags.map(String) : [];
  return {
    page_id: String(payload.page_id),
    policy_ref: String(payload.policy_ref),
    categories: new Set(cats),
    tags: new Set(tags),
    read_restricted: readRestricted,
  };
}

export function pageAccessContext(state: StoredPageState): PageAccessContext {
  return contextFromPayload(state.latest_payload, state.read_restricted);
}

function rejectSubmission(
  status: SubmissionStatus,
  httpStatus: number,
  message: string,
  pageId: string | null,
  issues: Record<string, string>[],
  review: Record<string, unknown> | null,
  similarPages: readonly Record<string, unknown>[] = [],
): SubmissionResult {
  return {
    ok: false,
    status,
    httpStatus,
    message,
    page_id: pageId,
    revision: null,
    read_restricted: null,
    review_by: null,
    issues,
    review,
    similar_pages: similarPages,
  };
}

async function validateSubmissionInclusions(
  storage: WikiStorage,
  rules: readonly AccessRule[],
  principal: Principal,
  sourceIp: string | null,
  page: Record<string, unknown>,
): Promise<SubmissionResult | null> {
  const forbiddenIssues: Record<string, string>[] = [];
  const missingIssues: Record<string, string>[] = [];
  const inclusions = Array.isArray(page.inclusion_blocks) ? page.inclusion_blocks : [];

  for (let idx = 0; idx < inclusions.length; idx++) {
    const blk = inclusions[idx] as Record<string, unknown>;
    const targetPageId = String(blk.target_page_id ?? "");
    const targetBlockId = String(blk.target_block_id ?? "");
    const targetRev = Number(blk.target_revision ?? 0);
    const path = `$.inclusion_blocks[${idx}]`;

    const targetState = await storage.getPageState(targetPageId);
    if (!targetState || targetState.deleted_at !== null) {
      missingIssues.push({
        path,
        reason: `Inclusion target page '${targetPageId}' does not exist or was deleted.`,
      });
      continue;
    }

    const readDecision = evaluateAccess(
      rules,
      principal,
      Action.READ,
      pageAccessContext(targetState),
      sourceIp,
    );
    if (!readDecision.allowed) {
      forbiddenIssues.push({
        path,
        reason: `Read permission denied for inclusion target page '${targetPageId}': ${readDecision.reason}`,
      });
      continue;
    }

    const targetPayload = await storage.getRevision(targetPageId, targetRev);
    if (!targetPayload) {
      missingIssues.push({
        path,
        reason: `Inclusion target revision ${targetRev} not found on page '${targetPageId}'.`,
      });
      continue;
    }

    if (!extractAllBlockIds(targetPayload).has(targetBlockId)) {
      missingIssues.push({
        path,
        reason: `Inclusion target anchor '${targetBlockId}' not found in '${targetPageId}' revision ${targetRev}.`,
      });
    }
  }

  if (forbiddenIssues.length > 0) {
    return rejectSubmission(
      "forbidden",
      403,
      "Forbidden: inclusion references target page(s) without read permission.",
      String(page.page_id),
      [...forbiddenIssues, ...missingIssues],
      null,
    );
  }
  if (missingIssues.length > 0) {
    return rejectSubmission(
      "validation_failed",
      422,
      `Inclusion target validation failed (${missingIssues.length} error(s)).`,
      String(page.page_id),
      missingIssues,
      null,
    );
  }
  return null;
}

export async function submitWikiVersion(opts: {
  storage: WikiStorage;
  reviewer: ContentReviewer;
  principal: Principal;
  sourceIp: string | null;
  page: Record<string, unknown>;
  baseRevision: number | null;
  requestedReadRestricted: boolean | null;
  vectorIndex?: VectorIndex | null;
  ownerActorId?: string | null;
  queryStore?: QueryStore | null;
  confirmNewPage?: boolean;
  scorer?: PageScorer | null;
  db?: D1Database | null;
}): Promise<SubmissionResult> {
  const { storage, reviewer, principal, sourceIp, baseRevision, requestedReadRestricted } = opts;
  // Accept Chinese enum input; store canonical English values.
  const page = normalizeContractEnums(opts.page);
  const rawPageId =
    typeof page === "object" && page !== null && page.page_id ? String(page.page_id) : null;

  if (!principal.authenticated || !principal.actor_id) {
    return rejectSubmission(
      "unauthenticated",
      401,
      "Authentication is required to submit a formal Wiki version.",
      rawPageId,
      [{ path: "$", reason: "Caller is not authenticated." }],
      null,
    );
  }
  if (!isEmailVerifiedPrincipal(principal)) {
    const msg = unverifiedEmailMessage(principal, "writing");
    return rejectSubmission("forbidden", 403, msg, rawPageId, [{ path: "$", reason: msg }], null);
  }

  const structuralIssues = validatePage(page);
  if (structuralIssues.length > 0) {
    return rejectSubmission(
      "validation_failed",
      422,
      `Submission rejected: ${structuralIssues.length} structural/contract error(s).`,
      rawPageId,
      structuralIssues.map((i) => ({ path: i.path, reason: i.reason })),
      null,
    );
  }

  const pageId = String(page.page_id);
  const revision = Number(page.revision);

  if (page.actor_id !== principal.actor_id) {
    return rejectSubmission(
      "forbidden",
      403,
      `actor_id '${String(page.actor_id)}' does not match authenticated identity '${principal.actor_id}'.`,
      pageId,
      [
        {
          path: "$.actor_id",
          reason: `Declared actor_id '${String(page.actor_id)}' must match authenticated caller '${principal.actor_id}'.`,
        },
      ],
      null,
    );
  }

  const existing = await storage.getPageState(pageId);
  const rules = await storage.listAccessRules();
  let weakSimilarHints: Record<string, unknown>[] = [];
  let effectiveRestricted: boolean;
  let pendingAuthorRule: AccessRule | null = null;
  let previousPayload: Record<string, unknown> | null = null;
  let newlyRetired = new Set<string>();

  if (!existing) {
    if (baseRevision !== null || revision !== 1) {
      return rejectSubmission(
        "version_conflict",
        409,
        "Initial page creation requires revision=1 and base_revision=None.",
        pageId,
        [
          {
            path: "$.revision",
            reason: `Page '${pageId}' does not exist yet; expected revision=1 and base_revision=None, got revision=${revision}, base_revision=${String(baseRevision)}.`,
          },
        ],
        null,
      );
    }

    [, effectiveRestricted] = resolvePagePolicyState(
      null,
      null,
      String(page.policy_ref),
      requestedReadRestricted,
      String(page.policy_ref),
    );
    const targetCtx = contextFromPayload(page, effectiveRestricted);
    const decision = evaluateAccess(rules, principal, Action.CREATE, targetCtx, sourceIp);
    if (!decision.allowed) {
      return rejectSubmission(
        "forbidden",
        403,
        `Forbidden (create): ${decision.reason}`,
        pageId,
        [{ path: "$", reason: decision.reason }],
        null,
      );
    }

    if (opts.queryStore && !opts.confirmNewPage) {
      let similarPages: Record<string, unknown>[] = [];
      try {
        const similar = await findSimilarWikiPages({
          storage,
          queryStore: opts.queryStore,
          principal,
          sourceIp,
          title: String(page.title),
          symptoms: Array.isArray(page.symptoms) ? page.symptoms.map(String) : [],
          searchPhrases: Array.isArray(page.search_phrases) ? page.search_phrases.map(String) : [],
          tags: Array.isArray(page.tags) ? page.tags.map(String) : [],
          limit: 5,
          vectorIndex: opts.vectorIndex,
        });
        similarPages = (similar.similar_pages as Record<string, unknown>[]) ?? [];
      } catch (err) {
        console.warn("Similar-page check failed, proceeding:", err);
      }
      const [strong, weak] = splitSimilarMatches(similarPages);
      weakSimilarHints = weak.slice(0, 3);
      if (strong.length > 0) {
        const top = strong[0];
        return rejectSubmission(
          "similar_page_exists",
          409,
          `Creation blocked: ${strong.length} strongly similar page(s) already exist, closest is '${String(top.page_id)}' (revision ${String(top.revision)}). ${SIMILAR_PAGE_GUIDANCE}`,
          pageId,
          strong.map((m) => ({
            path: "$.page_id",
            reason: `Similar page '${String(m.page_id)}' (revision ${String(m.revision)}, score ${String(m.score)}): ${(m.reasons as string[]).join("; ")}`,
          })),
          null,
          strong,
        );
      }
    }

    const ruleOwner = opts.ownerActorId ?? principal.actor_id;
    if (ruleOwner && findPageOwnerActorIds(rules, pageId).size === 0) {
      pendingAuthorRule = buildAuthorAccessRule(pageId, ruleOwner);
    }
  } else {
    if (existing.deleted_at !== null) {
      return rejectSubmission(
        "page_deleted",
        410,
        `Page '${pageId}' has been deleted and cannot be updated.`,
        pageId,
        [{ path: "$.page_id", reason: "Target page is deleted." }],
        null,
      );
    }
    if (existing.locked_by !== null) {
      return rejectSubmission(
        "page_locked",
        423,
        `Page '${pageId}' is locked by '${existing.locked_by}'; unlock before modifying.`,
        pageId,
        [{ path: "$.page_id", reason: `Page is locked by '${existing.locked_by}'.` }],
        null,
      );
    }
    if (baseRevision !== existing.current_revision) {
      return rejectSubmission(
        "version_conflict",
        409,
        `Version conflict on '${pageId}': current revision is ${existing.current_revision}, received base_revision=${String(baseRevision)}. ${VERSION_CONFLICT_GUIDANCE}`,
        pageId,
        [
          {
            path: "$.revision",
            reason: `Base revision mismatch: expected ${existing.current_revision}, got ${String(baseRevision)}.`,
          },
        ],
        null,
      );
    }

    const transitionIssues = validatePageTransition(
      page,
      existing.latest_payload,
      existing.retired_block_ids,
    );
    if (transitionIssues.length > 0) {
      return rejectSubmission(
        "validation_failed",
        422,
        `Revision transition rejected: ${transitionIssues.length} error(s).`,
        pageId,
        transitionIssues.map((i) => ({ path: i.path, reason: i.reason })),
        null,
      );
    }

    const ownerActorIds = findPageOwnerActorIds(rules, pageId);
    const existingCtx = pageAccessContext(existing);
    const modifyDecision = evaluateAccess(rules, principal, Action.MODIFY, existingCtx, sourceIp);
    if (!modifyDecision.allowed) {
      return rejectSubmission(
        "forbidden",
        403,
        `Forbidden (modify): ${modifyDecision.reason}`,
        pageId,
        [{ path: "$", reason: modifyDecision.reason }],
        null,
      );
    }

    [, effectiveRestricted] = resolvePagePolicyState(
      existing.policy_ref,
      existing.read_restricted,
      String(page.policy_ref),
      requestedReadRestricted,
      existing.policy_ref,
    );
    const afterCtx = contextFromPayload(page, effectiveRestricted);
    const visibilityAltered =
      effectiveRestricted !== existing.read_restricted ||
      visibilityChangedByMetadata(existingCtx, afterCtx, rules, [principal], [sourceIp]);
    if (visibilityAltered) {
      const permDecision = evaluateVisibilityManagement(
        rules,
        principal,
        existingCtx,
        sourceIp,
        ownerActorIds,
      );
      if (!permDecision.allowed) {
        return rejectSubmission(
          "forbidden",
          403,
          `Forbidden: updating tags, categories, or policy in a way that alters read visibility requires the page owner or manage_permissions (${permDecision.reason}).`,
          pageId,
          [{ path: "$.policy_ref", reason: permDecision.reason }],
          null,
        );
      }
    }

    previousPayload = existing.latest_payload;
    const prevBlockIds = extractAllBlockIds(existing.latest_payload);
    const currBlockIds = extractAllBlockIds(page);
    newlyRetired = new Set([...prevBlockIds].filter((id) => !currBlockIds.has(id)));
  }

  const inclusionError = await validateSubmissionInclusions(
    storage,
    rules,
    principal,
    sourceIp,
    page,
  );
  if (inclusionError) return inclusionError;

  const outcome = await reviewer.review(page, previousPayload);
  const nowIso = utcNowIso();
  const serializedReviewIssues = outcome.issues.map((item) => ({
    path: item.path,
    reason: item.reason,
    needed_material: item.needed_material,
  }));
  const reviewId = `revlog-${randomHex(8)}`;
  const reviewEntry: ReviewLogEntry = {
    review_id: reviewId,
    page_id: pageId,
    revision,
    actor_id: principal.actor_id,
    status: outcome.status,
    model: outcome.model,
    latency_ms: outcome.latency_ms,
    prompt_tokens: outcome.usage.prompt_tokens,
    completion_tokens: outcome.usage.completion_tokens,
    issues: serializedReviewIssues,
    created_at: nowIso,
  };
  await storage.recordReviewLog(reviewEntry);

  const reviewMeta: Record<string, unknown> = {
    review_id: reviewId,
    status: outcome.status,
    model: outcome.model,
    latency_ms: outcome.latency_ms,
    summary: outcome.summary,
    usage: {
      prompt_tokens: outcome.usage.prompt_tokens,
      completion_tokens: outcome.usage.completion_tokens,
      total_tokens: outcome.usage.total_tokens,
    },
  };

  if (outcome.status === "rejected") {
    return rejectSubmission(
      "review_rejected",
      422,
      `Automated content review rejected submission: ${outcome.summary}`,
      pageId,
      serializedReviewIssues,
      reviewMeta,
    );
  }
  if (outcome.status === "unavailable") {
    return rejectSubmission(
      "review_unavailable",
      503,
      `Automated content review unavailable (retryable): ${outcome.summary}`,
      pageId,
      serializedReviewIssues,
      reviewMeta,
    );
  }

  // Re-verify authorization and page state immediately before committing to
  // close the TOCTOU window while automated content review was in flight.
  const freshRules = await storage.listAccessRules();
  if (!existing) {
    const freshTargetCtx = contextFromPayload(page, effectiveRestricted);
    const freshCreateDecision = evaluateAccess(
      freshRules,
      principal,
      Action.CREATE,
      freshTargetCtx,
      sourceIp,
    );
    if (!freshCreateDecision.allowed) {
      return rejectSubmission(
        "forbidden",
        403,
        `Forbidden (create): ${freshCreateDecision.reason}`,
        pageId,
        [{ path: "$", reason: freshCreateDecision.reason }],
        reviewMeta,
      );
    }
  } else {
    const freshExisting = await storage.getPageState(pageId);
    if (!freshExisting || freshExisting.deleted_at !== null) {
      return rejectSubmission(
        "page_deleted",
        410,
        `Page '${pageId}' has been deleted and cannot be updated.`,
        pageId,
        [{ path: "$.page_id", reason: "Target page is deleted." }],
        reviewMeta,
      );
    }
    if (freshExisting.locked_by !== null) {
      return rejectSubmission(
        "page_locked",
        423,
        `Page '${pageId}' is locked by '${freshExisting.locked_by}'; unlock before modifying.`,
        pageId,
        [{ path: "$.page_id", reason: `Page is locked by '${freshExisting.locked_by}'.` }],
        reviewMeta,
      );
    }
    if (baseRevision !== freshExisting.current_revision) {
      return rejectSubmission(
        "version_conflict",
        409,
        `Version conflict on '${pageId}': current revision is ${freshExisting.current_revision}, received base_revision=${String(baseRevision)}. ${VERSION_CONFLICT_GUIDANCE}`,
        pageId,
        [
          {
            path: "$.revision",
            reason: `Base revision mismatch: expected ${freshExisting.current_revision}, got ${String(baseRevision)}.`,
          },
        ],
        reviewMeta,
      );
    }
    const freshExistingCtx = pageAccessContext(freshExisting);
    const freshModifyDecision = evaluateAccess(
      freshRules,
      principal,
      Action.MODIFY,
      freshExistingCtx,
      sourceIp,
    );
    if (!freshModifyDecision.allowed) {
      return rejectSubmission(
        "forbidden",
        403,
        `Forbidden (modify): ${freshModifyDecision.reason}`,
        pageId,
        [{ path: "$", reason: freshModifyDecision.reason }],
        reviewMeta,
      );
    }
    const freshOwners = findPageOwnerActorIds(freshRules, pageId);
    const freshAfterCtx = contextFromPayload(page, effectiveRestricted);
    const freshVisibilityAltered =
      effectiveRestricted !== freshExisting.read_restricted ||
      visibilityChangedByMetadata(freshExistingCtx, freshAfterCtx, freshRules, [principal], [sourceIp]);
    if (freshVisibilityAltered) {
      const freshPermDecision = evaluateVisibilityManagement(
        freshRules,
        principal,
        freshExistingCtx,
        sourceIp,
        freshOwners,
      );
      if (!freshPermDecision.allowed) {
        return rejectSubmission(
          "forbidden",
          403,
          `Forbidden: updating tags, categories, or policy in a way that alters read visibility requires the page owner or manage_permissions (${freshPermDecision.reason}).`,
          pageId,
          [{ path: "$.policy_ref", reason: freshPermDecision.reason }],
          reviewMeta,
        );
      }
    }
  }

  let pageToSave = page;
  let scoreOutcomeToPersist: Awaited<ReturnType<PageScorer["scorePage"]>> | null = null;
  if (opts.scorer) {
    try {
      const scoreOut = await opts.scorer.scorePage(page);
      if (scoreOut.status === "scored") {
        pageToSave = { ...page, quality_score: scoreOut.overall_score };
        scoreOutcomeToPersist = scoreOut;
      }
    } catch (err) {
      console.warn("Decisions scoring failed during submission, keeping submitted quality_score:", err);
    }
  }

  let saved: StoredPageState;
  try {
    saved = await storage.saveVersion(
      pageToSave,
      baseRevision,
      effectiveRestricted,
      newlyRetired,
      nowIso,
      pendingAuthorRule,
    );
  } catch (err) {
    if (err instanceof VersionConflictError) {
      return rejectSubmission(
        "version_conflict",
        409,
        `${err.message} ${VERSION_CONFLICT_GUIDANCE}`,
        pageId,
        [{ path: "$.revision", reason: err.message }],
        reviewMeta,
      );
    }
    throw err;
  }

  if (scoreOutcomeToPersist && scoreOutcomeToPersist.status === "scored" && opts.db) {
    try {
      const nextDt = new Date(nowIso);
      nextDt.setUTCDate(nextDt.getUTCDate() + 30);
      await upsertPageScore(opts.db, {
        page_id: saved.page_id,
        revision: saved.current_revision,
        scorer_model: scoreOutcomeToPersist.scorer_model,
        overall_score: scoreOutcomeToPersist.overall_score,
        evidence_score: scoreOutcomeToPersist.evidence_score,
        grounding_score: scoreOutcomeToPersist.grounding_score,
        freshness_score: scoreOutcomeToPersist.freshness_score,
        needs_maintenance_prob: scoreOutcomeToPersist.needs_maintenance_prob,
        confidence: scoreOutcomeToPersist.confidence,
        scored_at: nowIso,
        next_review_at: nextDt.toISOString().replace(/\.\d{3}Z$/, "Z"),
      });
    } catch (err) {
      console.warn("Failed to persist page_scores on submission:", err);
    }
  }

  if (opts.vectorIndex) {
    try {
      await opts.vectorIndex.indexPage({
        page_id: saved.page_id,
        title: saved.title,
        revision: saved.current_revision,
        page_kind: saved.page_kind,
        text: buildPageEmbeddingText(page),
      });
    } catch (err) {
      console.warn(`Vector indexing failed for page ${saved.page_id}:`, err);
    }
  }

  return {
    ok: true,
    status: "saved",
    httpStatus: baseRevision === null ? 201 : 200,
    message:
      `Saved formal version ${saved.page_id} revision ${saved.current_revision}.` +
      (weakSimilarHints.length > 0
        ? " Note: similar existing pages were found (see similar_pages); consider merging into them next time instead of creating new pages."
        : ""),
    page_id: saved.page_id,
    revision: saved.current_revision,
    read_restricted: saved.read_restricted,
    review_by: String(page.review_by),
    issues: [],
    review: reviewMeta,
    similar_pages: weakSimilarHints,
  };
}

export async function readWikiPage(opts: {
  storage: WikiStorage;
  principal: Principal;
  sourceIp: string | null;
  pageId: string;
  revision: number | null;
  fields?: readonly string[] | null;
}): Promise<OperationResult> {
  let selectedFields: string[] | null = null;
  if (opts.fields) {
    const cleaned = [...new Set(opts.fields.map((f) => String(f).trim()).filter(Boolean))];
    if (cleaned.length > 0) {
      const invalid = cleaned.filter((f) => !(f in FIELD_SPECS_BY_NAME)).sort();
      if (invalid.length > 0) {
        return errResult(
          "validation_failed",
          422,
          `Unknown projection field(s): ${JSON.stringify(invalid)}.`,
          { invalid_fields: invalid },
        );
      }
      selectedFields = cleaned;
    }
  }

  const state = await opts.storage.getPageState(opts.pageId);
  if (!state || state.deleted_at !== null) {
    return errResult("not_found", 404, `Page '${opts.pageId}' not found.`);
  }

  const rules = await opts.storage.listAccessRules();
  const decision = evaluateAccess(
    rules,
    opts.principal,
    Action.READ,
    pageAccessContext(state),
    opts.sourceIp,
  );
  if (!decision.allowed) {
    return errResult("forbidden", 403, `Forbidden: ${decision.reason}`);
  }

  const targetRevision = opts.revision ?? state.current_revision;
  const payload =
    targetRevision === state.current_revision
      ? state.latest_payload
      : await opts.storage.getRevision(opts.pageId, targetRevision);
  if (!payload) {
    return errResult(
      "not_found",
      404,
      `Revision ${targetRevision} for page '${opts.pageId}' not found.`,
    );
  }

  const isHistoricalView = opts.revision !== null && targetRevision < state.current_revision;
  const shouldResolveInclusions =
    selectedFields === null || selectedFields.includes("inclusion_blocks");
  const resolvedInclusions = shouldResolveInclusions
    ? await resolvePageInclusions({
        storage: opts.storage,
        rules,
        principal: opts.principal,
        sourceIp: opts.sourceIp,
        page: payload,
        isHistoricalView,
      })
    : [];

  const today = new Date().toISOString().slice(0, 10);
  const projectedPage: Record<string, unknown> = selectedFields
    ? Object.fromEntries(selectedFields.filter((k) => k in payload).map((k) => [k, payload[k]]))
    : payload;

  return okResult("ok", `Loaded ${opts.pageId} revision ${targetRevision}.`, {
    page: projectedPage,
    projected_fields: selectedFields,
    current_revision: state.current_revision,
    requested_revision: targetRevision,
    is_historical_view: isHistoricalView,
    review_by: payload.review_by,
    review_by_reached: String(payload.review_by) <= today,
    read_restricted: state.read_restricted,
    locked_by: state.locked_by,
    resolved_inclusions: resolvedInclusions,
  });
}

export async function diffWikiRevisions(opts: {
  storage: WikiStorage;
  principal: Principal;
  sourceIp: string | null;
  pageId: string;
  fromRevision: number;
  toRevision: number;
}): Promise<OperationResult> {
  const state = await opts.storage.getPageState(opts.pageId);
  if (!state || state.deleted_at !== null) {
    return errResult("not_found", 404, `Page '${opts.pageId}' not found.`);
  }
  const rules = await opts.storage.listAccessRules();
  const decision = evaluateAccess(
    rules,
    opts.principal,
    Action.READ,
    pageAccessContext(state),
    opts.sourceIp,
  );
  if (!decision.allowed) {
    return errResult("forbidden", 403, `Forbidden: ${decision.reason}`);
  }

  const revA = await opts.storage.getRevision(opts.pageId, opts.fromRevision);
  const revB = await opts.storage.getRevision(opts.pageId, opts.toRevision);
  if (!revA || !revB) {
    const missing = !revA ? opts.fromRevision : opts.toRevision;
    return errResult("not_found", 404, `Revision ${missing} for page '${opts.pageId}' not found.`);
  }

  const blockArrayNames = new Set(BLOCK_ARRAY_KINDS.map(([name]) => name));
  const allKeys = [...new Set([...Object.keys(revA), ...Object.keys(revB)])].sort();
  const changedFields = allKeys.filter(
    (k) => JSON.stringify(revA[k]) !== JSON.stringify(revB[k]),
  );
  const fieldDiffs: Record<string, unknown> = {};
  for (const key of changedFields) {
    if (!blockArrayNames.has(key)) {
      fieldDiffs[key] = { before: revA[key], after: revB[key] };
    }
  }

  const tagsA = new Set(Array.isArray(revA.tags) ? revA.tags.map(String) : []);
  const tagsB = new Set(Array.isArray(revB.tags) ? revB.tags.map(String) : []);
  const blocksA = new Map(iterAllBlocks(revA).map((b) => [String(b.id), b]));
  const blocksB = new Map(iterAllBlocks(revB).map((b) => [String(b.id), b]));

  const addedBlocks = [...blocksB.keys()].filter((id) => !blocksA.has(id)).sort();
  const removedBlocks = [...blocksA.keys()].filter((id) => !blocksB.has(id)).sort();
  const modifiedBlocks = [...blocksA.keys()]
    .filter((id) => blocksB.has(id) && JSON.stringify(blocksA.get(id)) !== JSON.stringify(blocksB.get(id)))
    .sort();

  return okResult(
    "ok",
    `Diffed ${opts.pageId} from revision ${opts.fromRevision} to ${opts.toRevision}.`,
    {
      page_id: opts.pageId,
      from_revision: opts.fromRevision,
      to_revision: opts.toRevision,
      from_change_note: revA.change_note ?? null,
      to_change_note: revB.change_note ?? null,
      to_update_reason: revB.update_reason ?? null,
      changed_fields: changedFields,
      added_tags: [...tagsB].filter((t) => !tagsA.has(t)).sort(),
      removed_tags: [...tagsA].filter((t) => !tagsB.has(t)).sort(),
      added_blocks: addedBlocks,
      modified_blocks: modifiedBlocks,
      removed_blocks: removedBlocks,
      field_diffs: fieldDiffs,
    },
  );
}

export async function listWikiRevisions(opts: {
  storage: WikiStorage;
  principal: Principal;
  sourceIp: string | null;
  pageId: string;
}): Promise<OperationResult> {
  const state = await opts.storage.getPageState(opts.pageId);
  if (!state || state.deleted_at !== null) {
    return errResult("not_found", 404, `Page '${opts.pageId}' not found.`);
  }
  const rules = await opts.storage.listAccessRules();
  const decision = evaluateAccess(
    rules,
    opts.principal,
    Action.READ,
    pageAccessContext(state),
    opts.sourceIp,
  );
  if (!decision.allowed) {
    return errResult("forbidden", 403, `Forbidden: ${decision.reason}`);
  }
  const revisions = await opts.storage.listRevisions(opts.pageId);
  return okResult("ok", `Found ${revisions.length} revision(s) for ${opts.pageId}.`, {
    page_id: opts.pageId,
    revisions,
  });
}

export async function lockWikiPage(opts: {
  storage: WikiStorage;
  principal: Principal;
  sourceIp: string | null;
  pageId: string;
}): Promise<OperationResult> {
  if (!opts.principal.authenticated || !opts.principal.actor_id) {
    return errResult("unauthenticated", 401, "Authentication required.");
  }
  if (!isEmailVerifiedPrincipal(opts.principal)) {
    return errResult("forbidden", 403, unverifiedEmailMessage(opts.principal, "writing"));
  }
  const state = await opts.storage.getPageState(opts.pageId);
  if (!state || state.deleted_at !== null) {
    return errResult("not_found", 404, `Page '${opts.pageId}' not found.`);
  }
  const rules = await opts.storage.listAccessRules();
  const decision = evaluateAccess(
    rules,
    opts.principal,
    Action.LOCK,
    pageAccessContext(state),
    opts.sourceIp,
  );
  if (!decision.allowed) {
    return errResult("forbidden", 403, `Forbidden (lock): ${decision.reason}`);
  }
  if (state.locked_by !== null && state.locked_by !== opts.principal.actor_id) {
    return errResult(
      "page_locked",
      423,
      `Page '${opts.pageId}' is already locked by '${state.locked_by}'.`,
      { page_id: opts.pageId, locked_by: state.locked_by },
    );
  }
  const lockedAt = utcNowIso();
  await opts.storage.setLock(opts.pageId, opts.principal.actor_id, lockedAt);
  return okResult("locked", `Locked ${opts.pageId}.`, {
    page_id: opts.pageId,
    locked_by: opts.principal.actor_id,
    locked_at: lockedAt,
  });
}

export async function unlockWikiPage(opts: {
  storage: WikiStorage;
  principal: Principal;
  sourceIp: string | null;
  pageId: string;
}): Promise<OperationResult> {
  if (!opts.principal.authenticated || !opts.principal.actor_id) {
    return errResult("unauthenticated", 401, "Authentication required.");
  }
  if (!isEmailVerifiedPrincipal(opts.principal)) {
    return errResult("forbidden", 403, unverifiedEmailMessage(opts.principal, "writing"));
  }
  const state = await opts.storage.getPageState(opts.pageId);
  if (!state || state.deleted_at !== null) {
    return errResult("not_found", 404, `Page '${opts.pageId}' not found.`);
  }
  const rules = await opts.storage.listAccessRules();
  const decision = evaluateAccess(
    rules,
    opts.principal,
    Action.UNLOCK,
    pageAccessContext(state),
    opts.sourceIp,
  );
  if (!decision.allowed) {
    return errResult("forbidden", 403, `Forbidden (unlock): ${decision.reason}`);
  }
  await opts.storage.setLock(opts.pageId, null, null);
  return okResult("unlocked", `Unlocked ${opts.pageId}.`, {
    page_id: opts.pageId,
    locked_by: null,
  });
}

export async function deleteWikiPage(opts: {
  storage: WikiStorage;
  principal: Principal;
  sourceIp: string | null;
  pageId: string;
  vectorIndex?: VectorIndex | null;
}): Promise<OperationResult> {
  if (!opts.principal.authenticated || !opts.principal.actor_id) {
    return errResult("unauthenticated", 401, "Authentication required.");
  }
  if (!isEmailVerifiedPrincipal(opts.principal)) {
    return errResult("forbidden", 403, unverifiedEmailMessage(opts.principal, "writing"));
  }
  const state = await opts.storage.getPageState(opts.pageId);
  if (!state || state.deleted_at !== null) {
    return errResult("not_found", 404, `Page '${opts.pageId}' not found.`);
  }
  const rules = await opts.storage.listAccessRules();
  const decision = evaluateAccess(
    rules,
    opts.principal,
    Action.DELETE,
    pageAccessContext(state),
    opts.sourceIp,
  );
  if (!decision.allowed) {
    return errResult("forbidden", 403, `Forbidden (delete): ${decision.reason}`);
  }
  const deletedAt = utcNowIso();
  await opts.storage.softDelete(opts.pageId, deletedAt);

  if (opts.vectorIndex) {
    try {
      await opts.vectorIndex.deleteByIds([opts.pageId]);
    } catch (err) {
      console.warn(`Vector delete failed for page ${opts.pageId}:`, err);
    }
  }
  return okResult("deleted", `Deleted ${opts.pageId}.`, {
    page_id: opts.pageId,
    deleted_at: deletedAt,
  });
}
