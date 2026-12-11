/**
 * Stable fragment reference resolution and historical source-version preservation.
 */

import type { Principal } from "./auth/identity";
import { Action, type AccessRule, type PageAccessContext, evaluateAccess } from "./auth/policy";
import { iterAllBlocks } from "./contract";
import type { WikiStorage } from "./storage/types";

const VERSION_SUFFIX_RE = /[-_]?v?[0-9]+(?:\.[0-9x]+)*$/i;

function groupVersionedTags(tags: readonly unknown[]): Map<string, Set<string>> {
  const families = new Map<string, Set<string>>();
  for (const raw of tags) {
    const tag = String(raw).trim().toLowerCase();
    if (!tag) continue;
    const family = tag.replace(VERSION_SUFFIX_RE, "").replace(/^[-_\s]+|[-_\s]+$/g, "");
    if (family && family !== tag) {
      let set = families.get(family);
      if (!set) {
        set = new Set<string>();
        families.set(family, set);
      }
      set.add(tag);
    }
  }
  return families;
}

export function detectApplicabilityConflicts(
  citingPage: Record<string, unknown>,
  targetPage: Record<string, unknown>,
): string[] {
  const conflicts: string[] = [];
  const citingFamilies = groupVersionedTags(
    Array.isArray(citingPage.tags) ? citingPage.tags : [],
  );
  const targetFamilies = groupVersionedTags(
    Array.isArray(targetPage.tags) ? targetPage.tags : [],
  );

  const shared = [...citingFamilies.keys()].filter((f) => targetFamilies.has(f)).sort();
  for (const family of shared) {
    const cSet = citingFamilies.get(family)!;
    const tSet = targetFamilies.get(family)!;
    let disjoint = true;
    for (const v of cSet) {
      if (tSet.has(v)) {
        disjoint = false;
        break;
      }
    }
    if (disjoint) {
      conflicts.push(
        `Tag applicability conflict on '${family}': citing page has ${JSON.stringify([...cSet].sort())}, target revision has ${JSON.stringify([...tSet].sort())}.`,
      );
    }
  }

  if (
    citingPage.applicability_status === "known" &&
    targetPage.applicability_status === "unknown"
  ) {
    conflicts.push(
      "Target source applicability_status is 'unknown' while citing page asserts 'known'.",
    );
  }
  return conflicts;
}

function findBlock(page: Record<string, unknown>, blockId: string): Record<string, unknown> | null {
  for (const blk of iterAllBlocks(page)) {
    if (blk.id === blockId) {
      return { ...blk };
    }
  }
  return null;
}

export async function resolvePageInclusions(opts: {
  storage: WikiStorage;
  rules: readonly AccessRule[];
  principal: Principal;
  sourceIp: string | null;
  page: Record<string, unknown>;
  isHistoricalView: boolean;
}): Promise<Record<string, unknown>[]> {
  const resolvedList: Record<string, unknown>[] = [];
  const inclusions = Array.isArray(opts.page.inclusion_blocks) ? opts.page.inclusion_blocks : [];

  for (const rawBlk of inclusions) {
    if (typeof rawBlk !== "object" || rawBlk === null) continue;
    const blk = rawBlk as Record<string, unknown>;
    const targetPageId = String(blk.target_page_id ?? "");
    const targetBlockId = String(blk.target_block_id ?? "");
    const pinnedRevision = Number(blk.target_revision ?? 0);

    const targetState = await opts.storage.getPageState(targetPageId);
    if (!targetState || targetState.deleted_at !== null) {
      resolvedList.push({
        inclusion_block_id: blk.id,
        status: "missing_target_page",
        target_page_id: targetPageId,
        target_block_id: targetBlockId,
        pinned_revision: pinnedRevision,
        resolved_revision: null,
        reason: `Referenced page '${targetPageId}' does not exist or was deleted.`,
      });
      continue;
    }

    const targetCats = Array.isArray(targetState.latest_payload.categories)
      ? targetState.latest_payload.categories.map((c) => String(c))
      : [];
    const targetTags = Array.isArray(targetState.latest_payload.tags)
      ? targetState.latest_payload.tags.map((t) => String(t))
      : [];
    const targetCtx: PageAccessContext = {
      page_id: targetState.page_id,
      policy_ref: targetState.policy_ref,
      categories: new Set(targetCats),
      tags: new Set(targetTags),
      read_restricted: targetState.read_restricted,
    };
    const decision = evaluateAccess(
      opts.rules,
      opts.principal,
      Action.READ,
      targetCtx,
      opts.sourceIp,
    );
    if (!decision.allowed) {
      resolvedList.push({
        inclusion_block_id: blk.id,
        status: "forbidden",
        target_page_id: targetPageId,
        target_block_id: targetBlockId,
        pinned_revision: pinnedRevision,
        resolved_revision: null,
        reason: `Read permission denied for referenced page '${targetPageId}'.`,
      });
      continue;
    }

    const effectiveRevision = opts.isHistoricalView
      ? pinnedRevision
      : targetState.current_revision;
    const targetPayload =
      effectiveRevision === targetState.current_revision
        ? targetState.latest_payload
        : await opts.storage.getRevision(targetPageId, effectiveRevision);

    if (!targetPayload) {
      resolvedList.push({
        inclusion_block_id: blk.id,
        status: "missing_target_revision",
        target_page_id: targetPageId,
        target_block_id: targetBlockId,
        pinned_revision: pinnedRevision,
        resolved_revision: effectiveRevision,
        reason: `Referenced revision ${effectiveRevision} of page '${targetPageId}' not found.`,
      });
      continue;
    }

    const targetBlock = findBlock(targetPayload, targetBlockId);
    if (!targetBlock) {
      resolvedList.push({
        inclusion_block_id: blk.id,
        status: "missing_anchor",
        target_page_id: targetPageId,
        target_block_id: targetBlockId,
        pinned_revision: pinnedRevision,
        resolved_revision: effectiveRevision,
        reason: `Stable anchor '${targetBlockId}' is missing in '${targetPageId}' revision ${effectiveRevision}.`,
      });
      continue;
    }

    const conflicts = opts.isHistoricalView
      ? []
      : detectApplicabilityConflicts(opts.page, targetPayload);
    const appSourceIds = Array.isArray(targetPayload.applicability_source_ids)
      ? [...targetPayload.applicability_source_ids]
      : [];

    resolvedList.push({
      inclusion_block_id: blk.id,
      status: conflicts.length > 0 ? "applicability_conflict" : "resolved",
      target_page_id: targetPageId,
      target_block_id: targetBlockId,
      pinned_revision: pinnedRevision,
      resolved_revision: effectiveRevision,
      conflicts,
      resolved_block: targetBlock,
      target_applicability: {
        status: targetPayload.applicability_status,
        description: targetPayload.applicability_description,
        source_ids: appSourceIds,
      },
    });
  }

  return resolvedList;
}
