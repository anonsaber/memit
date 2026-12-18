import { describe, expect, it } from "vitest";
import {
  deleteWikiPage,
  diffWikiRevisions,
  listWikiRevisions,
  lockWikiPage,
  readWikiPage,
  submitWikiVersion,
  unlockWikiPage,
} from "../src/wiki/submission.js";
import {
  analyzePageImpact,
  findPagesBySource,
  findPagesByTags,
  findSimilarWikiPages,
  listWikiTags,
  queryWikiGraph,
  searchWikiPages,
} from "../src/wiki/search-graph.js";
import { ANONYMOUS_PRINCIPAL } from "../src/wiki/auth/identity.js";
import { D1QueryStore } from "../src/wiki/storage/d1-wiki-store.js";
import { ADMIN_PRINCIPAL, StubReviewer, createTestHarness, makeValidPage } from "./helpers.js";

describe("D1 Storage, Submission Pipeline, Concurrency, Lock/Delete & Search/Graph", () => {
  it("submits, reads, updates with optimistic locking, diffs, locks, unlocks, and soft-deletes", async () => {
    const h = await createTestHarness();
    const pageV1 = makeValidPage();

    // 1. Submit revision 1
    const sub1 = await submitWikiVersion({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: pageV1,
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
    });
    expect(sub1.ok).toBe(true);
    expect(sub1.status).toBe("saved");
    expect(sub1.revision).toBe(1);

    // 2. Public read works anonymously by default
    const pubRead = await readWikiPage({
      storage: h.storage,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "198.51.100.1",
      pageId: "page-epel-install",
      revision: null,
    });
    expect(pubRead.ok).toBe(true);
    expect((pubRead.data.page as Record<string, unknown>).title).toBe(
      "Install EPEL Repository on Rocky Linux 9",
    );

    // 3. Field projection works
    const projRead = await readWikiPage({
      storage: h.storage,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "198.51.100.1",
      pageId: "page-epel-install",
      revision: null,
      fields: ["title", "tags"],
    });
    expect(projRead.ok).toBe(true);
    expect(Object.keys(projRead.data.page as Record<string, unknown>).sort()).toEqual([
      "tags",
      "title",
    ]);

    // 4. Optimistic locking rejects stale base_revision
    const pageV2 = makeValidPage({
      revision: 2,
      change_note: "Add dnf makecache verification.",
      tags: ["epel", "rocky-linux-9", "dnf", "infra-linux-base", "verified"],
    });
    const stale = await submitWikiVersion({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: pageV2,
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
    });
    expect(stale.ok).toBe(false);
    expect(stale.status).toBe("version_conflict");

    // 5. Update with correct base_revision succeeds
    const sub2 = await submitWikiVersion({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: pageV2,
      baseRevision: 1,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
    });
    expect(sub2.ok).toBe(true);
    expect(sub2.revision).toBe(2);

    // 6. Revisions list & diff
    const revs = await listWikiRevisions({
      storage: h.storage,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "10.0.0.1",
      pageId: "page-epel-install",
    });
    expect(revs.ok).toBe(true);
    expect((revs.data.revisions as unknown[]).length).toBe(2);

    const diff = await diffWikiRevisions({
      storage: h.storage,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "10.0.0.1",
      pageId: "page-epel-install",
      fromRevision: 1,
      toRevision: 2,
    });
    expect(diff.ok).toBe(true);
    expect((diff.data.added_tags as string[])).toContain("verified");

    // 7. Lock blocks modification until unlocked
    const locked = await lockWikiPage({
      storage: h.storage,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      pageId: "page-epel-install",
    });
    expect(locked.ok).toBe(true);

    const blockedEdit = await submitWikiVersion({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: makeValidPage({ revision: 3 }),
      baseRevision: 2,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
    });
    expect(blockedEdit.ok).toBe(false);
    expect(blockedEdit.status).toBe("page_locked");

    const unlocked = await unlockWikiPage({
      storage: h.storage,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      pageId: "page-epel-install",
    });
    expect(unlocked.ok).toBe(true);

    // 8. Soft delete preserves history
    const deleted = await deleteWikiPage({
      storage: h.storage,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      pageId: "page-epel-install",
    });
    expect(deleted.ok).toBe(true);

    const readAfterDelete = await readWikiPage({
      storage: h.storage,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "10.0.0.1",
      pageId: "page-epel-install",
      revision: null,
    });
    expect(readAfterDelete.ok).toBe(false);
  });

  it("rejects failed LLM review and blocks duplicate page creation unless confirm_new_page=true", async () => {
    const failingReviewer = new StubReviewer(() => ({
      status: "rejected",
      model: "stub-reviewer-v1",
      latency_ms: 5,
      summary: "Insufficient evidence.",
      issues: [{ path: "verification", reason: "No output shown", needed_material: "Command output" }],
      usage: { prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 },
    }));
    const hFail = await createTestHarness({ reviewer: failingReviewer });
    const rejected = await submitWikiVersion({
      storage: hFail.storage,
      reviewer: hFail.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: makeValidPage(),
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: hFail.queryStore,
    });
    expect(rejected.ok).toBe(false);
    expect(rejected.status).toBe("review_rejected");

    // Similar page gate
    const h = await createTestHarness();
    const first = await submitWikiVersion({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: makeValidPage(),
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
    });
    expect(first.ok).toBe(true);

    const dup = await submitWikiVersion({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: makeValidPage({ page_id: "page-epel-install-dup" }),
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
      confirmNewPage: false,
    });
    expect(dup.ok).toBe(false);
    expect(dup.status).toBe("similar_page_exists");

    const forced = await submitWikiVersion({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: makeValidPage({ page_id: "page-epel-install-dup" }),
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
      confirmNewPage: true,
    });
    expect(forced.ok).toBe(true);
  });

  it("supports FTS5 CJK + English search, tags, sources, impact analysis, and graph traversal", async () => {
    const h = await createTestHarness();
    const p1 = makeValidPage();
    const p2 = makeValidPage({
      page_id: "page-rocky9-crb",
      title: "Enable CRB Repository on Rocky Linux 9",
      summary: "Enable CodeReady Builder repository on Rocky Linux 9 before EPEL.",
      search_phrases: ["Rocky Linux 9 启用 CRB", "crb enable"],
      tags: ["rocky-linux-9", "crb", "dnf"],
      relations: [],
      inclusion_blocks: [
        {
          id: "blk-inc-1",
          position: 4,
          target_page_id: "page-epel-install",
          target_block_id: "blk-overview",
          target_revision: 1,
          source_ids: ["src-pdf-p7"],
        },
      ],
      changed_blocks: ["blk-overview", "blk-install-cmd", "blk-pdf-asset", "blk-inc-1"],
    });

    await submitWikiVersion({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: p1,
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
    });
    await submitWikiVersion({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: p2,
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
      confirmNewPage: true,
    });

    // FTS5 CJK search
    const cjkSearch = await searchWikiPages({
      storage: h.storage,
      queryStore: h.queryStore,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "10.0.0.1",
      query: "安装 EPEL",
      limit: 10,
    });
    expect((cjkSearch.results as Array<Record<string, unknown>>).length).toBeGreaterThanOrEqual(1);
    expect((cjkSearch.results as Array<Record<string, unknown>>)[0].page_id).toBe(
      "page-epel-install",
    );

    // Similar pages
    const sim = await findSimilarWikiPages({
      storage: h.storage,
      queryStore: h.queryStore,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "10.0.0.1",
      title: "Install EPEL Repository on Rocky Linux 9",
      symptoms: [],
      searchPhrases: ["dnf install epel-release"],
      tags: ["epel", "rocky-linux-9"],
      limit: 5,
    });
    expect((sim.similar_pages as unknown[]).length).toBeGreaterThanOrEqual(1);

    // Tags listing & vertical weaving
    const tagsList = await listWikiTags({
      storage: h.storage,
      queryStore: h.queryStore,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "10.0.0.1",
      prefix: null,
      limit: 50,
    });
    expect((tagsList.tags as Array<Record<string, unknown>>).some((t) => t.tag === "rocky-linux-9")).toBe(true);

    const byTags = await findPagesByTags({
      storage: h.storage,
      queryStore: h.queryStore,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "10.0.0.1",
      tags: ["rocky-linux-9", "dnf"],
      matchMode: "all",
      limit: 20,
    });
    expect((byTags.pages as unknown[]).length).toBe(2);

    // Source tracing
    const bySource = await findPagesBySource({
      storage: h.storage,
      queryStore: h.queryStore,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "10.0.0.1",
      sourceRef: "asset-manual-pdf",
      locatorPrefix: "page 7",
      limit: 20,
    });
    expect((bySource.pages as unknown[]).length).toBe(2);

    // Impact analysis
    const impact = await analyzePageImpact({
      storage: h.storage,
      queryStore: h.queryStore,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "10.0.0.1",
      pageId: "page-epel-install",
    });
    expect(impact).not.toBeNull();
    expect((impact!.citing_inclusion_pages as unknown[]).length).toBe(1);

    // Graph traversal
    const graph = await queryWikiGraph({
      storage: h.storage,
      queryStore: h.queryStore,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: "10.0.0.1",
      rootPageId: "page-epel-install",
      depth: 2,
      includeTagLinks: true,
    });
    expect((graph.nodes as unknown[]).length).toBe(2);
    expect((graph.edges as unknown[]).length).toBeGreaterThanOrEqual(1);
  });

  it("listActivePageSummaries avoids unindexed pages_fts SQL joins and merges FTS/tag fields accurately", async () => {
    const h = await createTestHarness();

    const pageA = makeValidPage({
      page_id: "page-summary-a",
      title: "Alpha Summary Page",
      summary: "Summary for Alpha testing active page summaries without unindexed joins.",
      symptoms: ["alpha-symptom [^src-pdf-p7]"],
      search_phrases: ["alpha phrase one", "alpha phrase two"],
      tags: ["alpha", "shared-tag", "summary-test"],
      recorded_at: "2026-12-01T10:00:00Z",
    });
    const pageB = makeValidPage({
      page_id: "page-summary-b",
      title: "Beta Summary Page",
      summary: "Summary for Beta testing graceful fallback when FTS and tags are absent.",
      tags: ["beta-temp", "shared-tag", "summary-test"],
      recorded_at: "2026-12-02T10:00:00Z",
    });
    const pageDeleted = makeValidPage({
      page_id: "page-summary-deleted",
      title: "Deleted Summary Page",
      recorded_at: "2026-12-03T10:00:00Z",
    });

    for (const page of [pageA, pageB, pageDeleted]) {
      const res = await submitWikiVersion({
        storage: h.storage,
        reviewer: h.reviewer,
        principal: ADMIN_PRINCIPAL,
        sourceIp: "10.0.0.1",
        page,
        baseRevision: null,
        requestedReadRestricted: null,
        confirmNewPage: true,
        queryStore: h.queryStore,
      });
      expect(res.ok).toBe(true);
    }

    // Force deterministic updated_at ordering (pageB newer than pageA)
    await h.db
      .prepare("UPDATE pages SET updated_at = ? WHERE page_id = ?")
      .bind("2026-12-01T10:00:00Z", "page-summary-a")
      .run();
    await h.db
      .prepare("UPDATE pages SET updated_at = ? WHERE page_id = ?")
      .bind("2026-12-02T10:00:00Z", "page-summary-b")
      .run();

    // Remove FTS row and tags for pageB to verify graceful defaults
    await h.db.prepare("DELETE FROM pages_fts WHERE page_id = ?").bind("page-summary-b").run();
    await h.db.prepare("DELETE FROM page_tags WHERE page_id = ?").bind("page-summary-b").run();

    // Soft-delete pageDeleted to verify exclusion
    const delRes = await deleteWikiPage({
      storage: h.storage,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      pageId: "page-summary-deleted",
    });
    expect(delRes.ok).toBe(true);

    const preparedSql: string[] = [];
    const spyDb = new Proxy(h.db, {
      get(target, prop, receiver) {
        if (prop === "prepare") {
          return (query: string) => {
            preparedSql.push(query);
            return target.prepare(query);
          };
        }
        const value = Reflect.get(target, prop, receiver);
        return typeof value === "function" ? value.bind(target) : value;
      },
    });

    const summaries = await new D1QueryStore(spyDb).listActivePageSummaries();

    expect(preparedSql.length).toBeGreaterThanOrEqual(2);
    for (const sql of preparedSql) {
      expect(sql.toLowerCase()).not.toContain("join pages_fts");
    }

    expect(summaries.map((s) => s.page_id)).toEqual(["page-summary-b", "page-summary-a"]);

    const summaryB = summaries[0];
    expect(summaryB.title).toBe("");
    expect(summaryB.summary).toBe("");
    expect(summaryB.symptoms_text).toBe("");
    expect(summaryB.phrases_text).toBe("");
    expect(summaryB.tags).toEqual([]);
    expect(summaryB.current_revision).toBe(1);

    const summaryA = summaries[1];
    expect(summaryA.title).toBe("Alpha Summary Page");
    expect(summaryA.summary).toBe(
      "Summary for Alpha testing active page summaries without unindexed joins.",
    );
    expect(summaryA.symptoms_text).toContain("alpha-symptom");
    expect(summaryA.phrases_text).toContain("alpha phrase one");
    expect([...summaryA.tags].sort()).toEqual(["alpha", "shared-tag", "summary-test"]);
    expect(summaryA.current_revision).toBe(1);
  });
});
