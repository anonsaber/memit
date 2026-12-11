/**
 * Unattended background maintenance health scans and policy-checked updates.
 */

import type { Principal } from "./auth/identity";
import { Action, type AccessRule, type PageAccessContext, evaluateAccess } from "./auth/policy";
import { isAdminPrincipal, isEmailVerifiedPrincipal, randomHex, utcNowIso } from "./auth/users";
import { FIELD_SPECS_BY_NAME, extractAllRelations, parseConflictEntry } from "./contract";
import { resolvePageInclusions } from "./fragments";
import type { ContentReviewer } from "./review";
import type {
  MaintenanceRunRecord,
  QueryStore,
  StoredPageState,
  WikiStorage,
} from "./storage/types";
import { type SubmissionResult, submitWikiVersion } from "./submission";
import { type VectorIndex, type VectorPageInput, buildPageEmbeddingText } from "./vector-index";

export const METADATA_ONLY_FIELDS: ReadonlySet<string> = new Set([
  "revision",
  "recorded_at",
  "actor_id",
  "change_note",
  "search_phrases",
  "categories",
  "tags",
  "relations",
  "changed_blocks",
  "update_reason",
]);

function deepEqual(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (a === null || b === null || typeof a !== typeof b) return false;
  if (Array.isArray(a) || Array.isArray(b)) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
    return a.every((v, i) => deepEqual(v, b[i]));
  }
  if (typeof a === "object" && typeof b === "object") {
    const objA = a as Record<string, unknown>;
    const objB = b as Record<string, unknown>;
    const keysA = Object.keys(objA);
    const keysB = Object.keys(objB);
    if (keysA.length !== keysB.length) return false;
    return keysA.every((k) => Object.prototype.hasOwnProperty.call(objB, k) && deepEqual(objA[k], objB[k]));
  }
  return false;
}

export function classifyMaintenanceDiff(
  previousPage: Record<string, unknown>,
  updatedPage: Record<string, unknown>,
): [boolean, string[]] {
  const allKeys = [...new Set([...Object.keys(previousPage), ...Object.keys(updatedPage)])].sort();
  const changedFields = allKeys.filter((k) => !deepEqual(previousPage[k], updatedPage[k]));
  const factualFields = changedFields.filter((f) => !METADATA_ONLY_FIELDS.has(f));
  return [factualFields.length > 0, factualFields];
}

function isReadable(
  state: StoredPageState,
  rules: readonly AccessRule[],
  principal: Principal,
  sourceIp: string | null,
): boolean {
  const payload = state.latest_payload;
  const ctx: PageAccessContext = {
    page_id: state.page_id,
    policy_ref: state.policy_ref,
    categories: new Set(Array.isArray(payload.categories) ? payload.categories.map(String) : []),
    tags: new Set(Array.isArray(payload.tags) ? payload.tags.map(String) : []),
    read_restricted: state.read_restricted,
  };
  return evaluateAccess(rules, principal, Action.READ, ctx, sourceIp).allowed;
}

async function checkVectorCoverage(
  vectorIndex: VectorIndex,
  allActive: readonly StoredPageState[],
): Promise<Record<string, unknown>> {
  let stored;
  try {
    stored = await vectorIndex.getByIds(allActive.map((s) => s.page_id));
  } catch (err) {
    console.warn("Vector coverage check failed:", err);
    return { enabled: true, scanned: allActive.length, error: String(err) };
  }
  const indexedRevision = new Map<string, unknown>();
  for (const r of stored) {
    indexedRevision.set(r.page_id, r.metadata.revision);
  }
  const toRepair: VectorPageInput[] = [];
  for (const state of allActive) {
    if (indexedRevision.get(state.page_id) !== state.current_revision) {
      toRepair.push({
        page_id: state.page_id,
        title: state.title,
        revision: state.current_revision,
        page_kind: state.page_kind,
        text: buildPageEmbeddingText(state.latest_payload),
      });
    }
  }
  let failed: string[] = [];
  if (toRepair.length > 0) {
    failed = await vectorIndex.indexPages(toRepair);
  }
  return {
    enabled: true,
    scanned: allActive.length,
    indexed: allActive.length - toRepair.length,
    repaired: toRepair.length - failed.length,
    failed: [...failed].sort(),
  };
}

export async function inspectWikiHealth(opts: {
  storage: WikiStorage;
  queryStore: QueryStore;
  principal: Principal;
  sourceIp: string | null;
  asOfDate: string | null;
  vectorIndex?: VectorIndex | null;
  repairVectors?: boolean;
  scanAll?: boolean;
}): Promise<Record<string, unknown>> {
  const checkDate = opts.asOfDate || new Date().toISOString().slice(0, 10);
  const rules = await opts.storage.listAccessRules();
  const allActive = await opts.queryStore.listActivePages();
  const readable = opts.scanAll
    ? [...allActive]
    : allActive.filter((s) => isReadable(s, rules, opts.principal, opts.sourceIp));

  const connectedIds = new Set<string>();
  for (const state of readable) {
    for (const [, targetPageId] of extractAllRelations(state.latest_payload)) {
      connectedIds.add(state.page_id);
      connectedIds.add(targetPageId);
    }
  }

  const pastReviewBy: Record<string, unknown>[] = [];
  const brokenInclusions: Record<string, unknown>[] = [];
  const isolatedPages: string[] = [];
  const openConflicts: Record<string, unknown>[] = [];
  const pagesMissingRegistryFields: Record<string, unknown>[] = [];
  const tagVariants = new Map<string, Set<string>>();
  const inclusionPages: StoredPageState[] = [];

  for (const state of readable) {
    const payload = state.latest_payload;
    const missingFields = Object.keys(FIELD_SPECS_BY_NAME)
      .filter((k) => !(k in payload))
      .sort();
    if (missingFields.length > 0) {
      pagesMissingRegistryFields.push({ page_id: state.page_id, missing_fields: missingFields });
    }

    if (String(payload.review_by ?? "") <= checkDate) {
      pastReviewBy.push({
        page_id: state.page_id,
        title: state.title,
        review_by: payload.review_by,
        review_basis: payload.review_basis,
      });
    }

    if (!connectedIds.has(state.page_id)) {
      isolatedPages.push(state.page_id);
    }

    const tags = Array.isArray(payload.tags) ? payload.tags : [];
    for (const tag of tags) {
      const s = String(tag);
      const lower = s.toLowerCase();
      const set = tagVariants.get(lower) ?? new Set<string>();
      set.add(s);
      tagVariants.set(lower, set);
    }

    const conflicts = Array.isArray(payload.conflicts) ? payload.conflicts : [];
    const openItems = conflicts.filter((c) => {
      const parsed = parseConflictEntry(String(c));
      return parsed !== null && parsed[0] === "open";
    });
    if (openItems.length > 0) {
      openConflicts.push({ page_id: state.page_id, open_count: openItems.length });
    }

    if (Array.isArray(payload.inclusion_blocks) && payload.inclusion_blocks.length > 0) {
      inclusionPages.push(state);
    }
  }

  const resolvedLists = await Promise.all(
    inclusionPages.map((state) =>
      resolvePageInclusions({
        storage: opts.storage,
        rules,
        principal: opts.principal,
        sourceIp: opts.sourceIp,
        page: state.latest_payload,
        isHistoricalView: false,
      }),
    ),
  );
  for (let i = 0; i < inclusionPages.length; i++) {
    const state = inclusionPages[i];
    for (const item of resolvedLists[i]) {
      if (item.status !== "resolved") {
        brokenInclusions.push({ page_id: state.page_id, ...item });
      }
    }
  }

  const inconsistentTags: Record<string, string[]> = {};
  for (const [canonical, variants] of [...tagVariants.entries()].sort((a, b) =>
    a[0] < b[0] ? -1 : 1,
  )) {
    if (variants.size > 1) {
      inconsistentTags[canonical] = [...variants].sort();
    }
  }

  let vectorCoverage: Record<string, unknown>;
  if (opts.vectorIndex) {
    if (opts.repairVectors ?? true) {
      vectorCoverage = await checkVectorCoverage(opts.vectorIndex, allActive);
    } else {
      vectorCoverage = { enabled: false, skipped: "authentication_required" };
    }
  } else {
    vectorCoverage = { enabled: false };
  }

  return {
    as_of_date: checkDate,
    scanned_page_count: readable.length,
    past_review_by_pages: pastReviewBy,
    broken_inclusions: brokenInclusions,
    isolated_pages: isolatedPages.sort(),
    inconsistent_tags: inconsistentTags,
    open_conflicts: openConflicts,
    pages_missing_registry_fields: pagesMissingRegistryFields,
    vector_coverage: vectorCoverage,
  };
}

export async function backfillVectorIndex(opts: {
  queryStore: QueryStore;
  vectorIndex: VectorIndex;
  principal: Principal;
  limit?: number;
}): Promise<Record<string, unknown>> {
  if (!opts.principal.authenticated || !opts.principal.actor_id) {
    return { ok: false, status: "unauthenticated", message: "Authentication required." };
  }
  if (!isAdminPrincipal(opts.principal)) {
    return { ok: false, status: "forbidden", message: "Admin role is required." };
  }
  const bounded = Math.max(1, Math.min(opts.limit ?? 100, 1000));
  const targets = (await opts.queryStore.listActivePages()).slice(0, bounded);
  const failed = await opts.vectorIndex.indexPages(
    targets.map((state) => ({
      page_id: state.page_id,
      title: state.title,
      revision: state.current_revision,
      page_kind: state.page_kind,
      text: buildPageEmbeddingText(state.latest_payload),
    })),
  );
  return {
    ok: true,
    status: "backfilled",
    scanned: targets.length,
    indexed: targets.length - failed.length,
    failed: [...failed].sort(),
  };
}

export async function runAndRecordHealthScan(opts: {
  storage: WikiStorage;
  queryStore: QueryStore;
  principal: Principal;
  sourceIp: string | null;
  triggerSource: string;
  asOfDate: string | null;
  vectorIndex?: VectorIndex | null;
  repairVectors?: boolean;
  scanAll?: boolean;
}): Promise<MaintenanceRunRecord> {
  const report = await inspectWikiHealth({
    storage: opts.storage,
    queryStore: opts.queryStore,
    principal: opts.principal,
    sourceIp: opts.sourceIp,
    asOfDate: opts.asOfDate,
    vectorIndex: opts.vectorIndex,
    repairVectors: opts.repairVectors,
    scanAll: opts.scanAll,
  });
  const nowIso = utcNowIso();
  const record: MaintenanceRunRecord = {
    run_id: `maint-${randomHex(8)}`,
    trigger_source: opts.triggerSource,
    as_of_date: String(report.as_of_date),
    scanned_page_count: Number(report.scanned_page_count),
    past_review_by_count: (report.past_review_by_pages as unknown[]).length,
    broken_inclusion_count: (report.broken_inclusions as unknown[]).length,
    isolated_page_count: (report.isolated_pages as unknown[]).length,
    report,
    created_at: nowIso,
  };
  await opts.queryStore.recordMaintenanceRun(record);
  return record;
}

export async function runMaintenanceUpdate(opts: {
  storage: WikiStorage;
  reviewer: ContentReviewer;
  principal: Principal;
  sourceIp: string | null;
  page: Record<string, unknown>;
  baseRevision: number;
  metadataOnly: boolean;
  vectorIndex?: VectorIndex | null;
}): Promise<SubmissionResult> {
  const pageId = String(opts.page.page_id ?? "");
  if (!opts.principal.authenticated || !opts.principal.actor_id) {
    return {
      ok: false,
      status: "unauthenticated",
      httpStatus: 401,
      message: "Authentication required for maintenance updates.",
      page_id: pageId || null,
      revision: null,
      read_restricted: null,
      review_by: null,
      issues: [],
      review: null,
      similar_pages: [],
    };
  }
  if (!isEmailVerifiedPrincipal(opts.principal)) {
    return {
      ok: false,
      status: "forbidden",
      httpStatus: 403,
      message: "Email verification required for maintenance updates.",
      page_id: pageId || null,
      revision: null,
      read_restricted: null,
      review_by: null,
      issues: [],
      review: null,
      similar_pages: [],
    };
  }

  const existing = pageId ? await opts.storage.getPageState(pageId) : null;
  if (existing && existing.deleted_at === null) {
    const rules = await opts.storage.listAccessRules();
    const payload = existing.latest_payload;
    const ctx: PageAccessContext = {
      page_id: existing.page_id,
      policy_ref: existing.policy_ref,
      categories: new Set(Array.isArray(payload.categories) ? payload.categories.map(String) : []),
      tags: new Set(Array.isArray(payload.tags) ? payload.tags.map(String) : []),
      read_restricted: existing.read_restricted,
    };
    const modDecision = evaluateAccess(rules, opts.principal, Action.MODIFY, ctx, opts.sourceIp);
    if (!modDecision.allowed) {
      const readDecision = evaluateAccess(rules, opts.principal, Action.READ, ctx, opts.sourceIp);
      if (!readDecision.allowed) {
        return {
          ok: false,
          status: "validation_failed",
          httpStatus: 404,
          message: `Maintenance target page '${pageId}' does not exist.`,
          page_id: pageId || null,
          revision: null,
          read_restricted: null,
          review_by: null,
          issues: [{ path: "$.page_id", reason: "Target page does not exist." }],
          review: null,
          similar_pages: [],
        };
      }
      return {
        ok: false,
        status: "forbidden",
        httpStatus: 403,
        message: `Forbidden: ${modDecision.reason}`,
        page_id: pageId || null,
        revision: null,
        read_restricted: null,
        review_by: null,
        issues: [],
        review: null,
        similar_pages: [],
      };
    }
  }
  if (!existing || existing.deleted_at !== null) {
    return {
      ok: false,
      status: "validation_failed",
      httpStatus: 404,
      message: `Maintenance target page '${pageId}' does not exist.`,
      page_id: pageId || null,
      revision: null,
      read_restricted: null,
      review_by: null,
      issues: [{ path: "$.page_id", reason: "Target page does not exist." }],
      review: null,
      similar_pages: [],
    };
  }

  const [hasFactualChanges, factualFields] = classifyMaintenanceDiff(
    existing.latest_payload,
    opts.page,
  );
  if (opts.metadataOnly && hasFactualChanges) {
    return {
      ok: false,
      status: "validation_failed",
      httpStatus: 422,
      message: `Maintenance declared metadata_only=True but modified factual fields: ${JSON.stringify(factualFields)}.`,
      page_id: pageId,
      revision: null,
      read_restricted: null,
      review_by: null,
      issues: [
        {
          path: "$",
          reason: `Factual fields changed (${JSON.stringify(factualFields)}); submit with metadata_only=False, new evidence, and full automated review.`,
        },
      ],
      review: null,
      similar_pages: [],
    };
  }

  if (hasFactualChanges) {
    const prevSources = existing.latest_payload.sources ?? [];
    const currSources = opts.page.sources ?? [];
    if (JSON.stringify(currSources) === JSON.stringify(prevSources)) {
      return {
        ok: false,
        status: "validation_failed",
        httpStatus: 422,
        message: "Automatic factual changes require new evidence in $.sources.",
        page_id: pageId,
        revision: null,
        read_restricted: null,
        review_by: null,
        issues: [
          {
            path: "$.sources",
            reason: `Factual fields changed (${JSON.stringify(factualFields)}) without adding or updating supporting source evidence.`,
          },
        ],
        review: null,
        similar_pages: [],
      };
    }
  }

  return submitWikiVersion({
    storage: opts.storage,
    reviewer: opts.reviewer,
    principal: opts.principal,
    sourceIp: opts.sourceIp,
    page: opts.page,
    baseRevision: opts.baseRevision,
    requestedReadRestricted: null,
    vectorIndex: opts.vectorIndex,
  });
}
