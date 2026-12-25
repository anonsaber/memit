/// <reference types="@cloudflare/vitest-pool-workers/types" />
import { applyD1Migrations, env } from "cloudflare:test";
import type { D1Migration } from "@cloudflare/vitest-pool-workers";
import { buildApp } from "../src/index.js";
import { MemoryBlobStore } from "../src/wiki/blobs.js";
import { D1EmailAssetStore, D1QueryStore, D1WikiStorage } from "../src/wiki/storage/d1-wiki-store.js";
import { resetSchemaMigrationCache } from "../src/wiki/storage/migrations.js";
import {
  D1SettingsStore,
  D1UserStore,
  RuntimeConfigHolder,
  type EnvConfigDefaults,
} from "../src/wiki/storage/d1-user-settings-store.js";
import {
  ChainIdentityAdapter,
  StaticTokenIdentityAdapter,
  type Principal,
} from "../src/wiki/auth/identity.js";
import { LocalTokenIdentityAdapter, utcNowIso } from "../src/wiki/auth/users.js";
import type { ContentReviewer, ReviewOutcome } from "../src/wiki/review.js";
import type { PageScorer } from "../src/wiki/scorer.js";
import type { JmapTransport } from "../src/wiki/jmap-mail.js";
import { NullVectorIndex } from "../src/wiki/vector-index.js";
import { ensureBootstrapAdminRule } from "../src/wiki/user-service.js";

export interface TestEnv {
  WIKI_DB: D1Database;
  WIKI_BLOBS: R2Bucket;
  TEST_MIGRATIONS: D1Migration[];
}

export function getTestEnv(): TestEnv {
  return env as unknown as TestEnv;
}

export async function resetTestDatabase(): Promise<D1Database> {
  resetSchemaMigrationCache();
  const testEnv = getTestEnv();
  const db = testEnv.WIKI_DB;
  await applyD1Migrations(db, testEnv.TEST_MIGRATIONS);

  const tables = [
    "schema_migrations",
    "pages_fts",
    "page_tags",
    "page_sources",
    "page_relations",
    "page_blocks",
    "retired_block_ids",
    "page_revisions",
    "review_logs",
    "pages",
    "access_rules",
    "submission_idempotency",
    "pending_emails",
    "assets",
    "maintenance_runs",
    "page_scores",
    "oauth_codes",
    "oauth_clients",
    "user_tokens",
    "users",
    "site_settings",
  ];
  for (const table of tables) {
    try {
      await db.prepare(`DELETE FROM ${table}`).run();
    } catch {
      // Ignore if virtual/missing
    }
  }
  return db;
}

export class StubReviewer implements ContentReviewer {
  public calls: Array<{ page: Record<string, unknown>; previous: Record<string, unknown> | null }> = [];
  private outcomeFactory: (
    page: Record<string, unknown>,
    previous: Record<string, unknown> | null,
  ) => ReviewOutcome;

  constructor(
    outcomeFactory?: (
      page: Record<string, unknown>,
      previous: Record<string, unknown> | null,
    ) => ReviewOutcome,
  ) {
    this.outcomeFactory =
      outcomeFactory ??
      (() => ({
        status: "approved",
        model: "stub-reviewer-v1",
        latency_ms: 4,
        summary: "All fields verified and consistent.",
        issues: [],
        usage: { prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 },
      }));
  }

  async review(
    page: Record<string, unknown>,
    previous: Record<string, unknown> | null,
  ): Promise<ReviewOutcome> {
    this.calls.push({ page, previous });
    return this.outcomeFactory(page, previous);
  }
}

export class RecordingJmapTransport implements JmapTransport {
  public sentMessages: Array<{ url: string; payload: Record<string, unknown> }> = [];

  async getJson(url: string): Promise<[number, Record<string, unknown>]> {
    return [
      200,
      {
        apiUrl: "https://jmap.example.test/api",
        primaryAccounts: {
          "urn:ietf:params:jmap:mail": "acct-1",
          "urn:ietf:params:jmap:submission": "acct-1",
        },
        accounts: {
          "acct-1": { name: "noreply@memit.test" },
        },
      },
    ];
  }

  async postJson(
    url: string,
    _headers: Record<string, string>,
    payload: Record<string, unknown>,
  ): Promise<[number, Record<string, unknown>]> {
    this.sentMessages.push({ url, payload });
    const calls = (payload.methodCalls as Array<[string, Record<string, unknown>, string]>) ?? [];
    const responses: Array<[string, Record<string, unknown>, string]> = [];
    for (const [method, _args, callId] of calls) {
      if (method === "Mailbox/get") {
        responses.push(["Mailbox/get", { list: [{ id: "mb-drafts", role: "drafts" }] }, callId]);
      } else if (method === "Mailbox/query") {
        responses.push(["Mailbox/query", { ids: ["mb-drafts"] }, callId]);
      } else if (method === "Identity/get") {
        responses.push([
          "Identity/get",
          { list: [{ id: "id-1", email: "noreply@memit.test" }] },
          callId,
        ]);
      } else if (method === "Email/set") {
        responses.push(["Email/set", { created: { msg1: { id: "email-1" } } }, callId]);
      } else if (method === "EmailSubmission/set") {
        responses.push(["EmailSubmission/set", { created: { sub1: { id: "sub-1" } } }, callId]);
      }
    }
    return [200, { methodResponses: responses }];
  }
}

export function makeValidPage(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    schema_version: 1,
    page_id: "page-epel-install",
    revision: 1,
    recorded_at: "2026-12-04T10:00:00Z",
    actor_id: "admin-1",
    policy_ref: "policy-public-read-default",
    change_note: "Initial installation guide extracted from vendor PDF manual page 7.",
    title: "Install EPEL Repository on Rocky Linux 9",
    page_kind: ["guide", "configuration"],
    language: "zh-CN",
    summary: "Install epel-release via dnf on Rocky Linux 9 and verify repository metadata.",
    search_phrases: ["Rocky Linux 9 安装 EPEL", "EPEL 9 安装", "dnf install epel-release"],
    categories: ["linux-packaging"],
    tags: ["epel", "rocky-linux-9", "dnf", "infra-linux-base"],
    applicability_status: "known",
    applicability_description: "Applies to Rocky Linux 9 x86_64 hosts with root dnf access.",
    applicability_source_ids: ["src-pdf-p7"],
    symptoms: [],
    prerequisites: [
      "CRB repository enabled, dnf package manager available, and root/sudo access. [^src-pdf-p7]",
    ],
    steps: [
      "#blk-install-cmd Install the epel-release repository package. [^src-pdf-p7]",
    ],
    verification: [
      "[passed] Run dnf repolist and check epel entry is enabled. => epel repository appears in enabled repo list. [^src-obs-run1]",
    ],
    constraints: [],
    decisions: [],
    claims: [
      "[observation] #blk-install-cmd epel-release installs cleanly via dnf on Rocky Linux 9. [^src-pdf-p7,src-obs-run1]",
    ],
    conflicts: [],
    relations: [
      "depends_on:page-rocky9-crb",
    ],
    changed_blocks: ["blk-overview", "blk-install-cmd", "blk-pdf-asset"],
    update_reason: "create",
    review_by: "2027-06-04",
    review_basis: "Rocky Linux 9 minor release cycle is roughly 6 months; re-verify on EOL or repo rename.",
    sources: [
      {
        id: "src-pdf-p7",
        kind: "file",
        ref: "asset-manual-pdf",
        locator: "page 7",
      },
      {
        id: "src-obs-run1",
        kind: "observation",
        ref: "obs-2026-12-04-rocky9",
        locator: "2026-12-04T09:55:00Z",
      },
    ],
    attachments: [
      {
        asset_id: "asset-manual-pdf",
        media_type: "application/pdf",
        caption: "Vendor Linux installation manual PDF",
      },
    ],
    text_blocks: [
      {
        id: "blk-overview",
        position: 1,
        role: "summary",
        text: "Vendor guide page 7 specifies installing epel-release with dnf.",
        source_ids: ["src-pdf-p7"],
      },
    ],
    code_blocks: [
      {
        id: "blk-install-cmd",
        position: 2,
        language: "bash",
        code: "sudo dnf install -y epel-release",
        source_ids: ["src-pdf-p7"],
      },
    ],
    asset_blocks: [
      {
        id: "blk-pdf-asset",
        position: 3,
        asset_id: "asset-manual-pdf",
        source_ids: ["src-pdf-p7"],
      },
    ],
    inclusion_blocks: [],
    quality_score: -1,
    ...overrides,
  };
}

export const ADMIN_PRINCIPAL: Principal = {
  actor_id: "admin-1",
  authenticated: true,
  roles: new Set(["admin"]),
  provider: "static",
  claims: { email: "admin@memit.test", email_verified: true },
};

export const EDITOR_PRINCIPAL: Principal = {
  actor_id: "editor-1",
  authenticated: true,
  roles: new Set(["editor"]),
  provider: "static",
  claims: { email: "editor@memit.test", email_verified: true },
};

export async function createTestHarness(opts?: {
  reviewer?: StubReviewer;
  scorer?: PageScorer | null;
  envOverrides?: Partial<EnvConfigDefaults>;
  staticTokens?: Record<string, Principal>;
}) {
  const db = await resetTestDatabase();
  const storage = new D1WikiStorage(db);
  const emailStore = new D1EmailAssetStore(db);
  const queryStore = new D1QueryStore(db);
  const userStore = new D1UserStore(db);
  const settingsStore = new D1SettingsStore(db);
  const blobs = new MemoryBlobStore();
  const reviewer = opts?.reviewer ?? new StubReviewer();
  const jmapTransport = new RecordingJmapTransport();

  await ensureBootstrapAdminRule(storage, utcNowIso());

  const defaults: EnvConfigDefaults = {
    llm_base_url: "https://llm.example.test/v1",
    llm_model: "gpt-4o-mini",
    llm_api_key: "test-llm-key",
    allow_self_registration: true,
    email_allowed_senders: ["trusted@example.test"],
    public_base_url: "https://memit.test",
    memit_email_token_secret: "test-email-token-secret-32-bytes-long",
    jmap_session_url: "https://jmap.example.test/.well-known/jmap",
    jmap_username: "noreply@memit.test",
    jmap_password: "jmap-secret-password",
    jmap_from_email: "noreply@memit.test",
    password_min_length: 12,
    force_https_redirect: false,
    oidc_issuer: "",
    oidc_audience: "",
    oidc_jwks_url: "",
    oidc_algorithms: ["RS256", "ES256"],
    oidc_actor_claim: "sub",
    oidc_roles_claim: "groups",
    oidc_provider_name: "oidc",
    bootstrap_admin_emails: [],
    ...opts?.envOverrides,
  };

  const runtimeConfigHolder = new RuntimeConfigHolder(defaults, settingsStore);
  const staticMap = opts?.staticTokens ?? {
    "admin-token": ADMIN_PRINCIPAL,
    "editor-token": EDITOR_PRINCIPAL,
  };
  const identityAdapter = new ChainIdentityAdapter([
    new LocalTokenIdentityAdapter(userStore),
    new StaticTokenIdentityAdapter(staticMap),
  ]);

  const app = buildApp({
    storage,
    emailStore,
    queryStore,
    blobs,
    reviewer,
    identityAdapter,
    userStore,
    runtimeConfigHolder,
    jmapTransport,
    vectorIndex: new NullVectorIndex(),
    allowSelfRegistration: defaults.allow_self_registration,
    forceHttpsRedirect: false,
    publicBaseUrl: defaults.public_base_url,
    bootstrapAdminEmails: defaults.bootstrap_admin_emails ?? [],
    scorer: opts?.scorer ?? null,
    db,
  });

  return {
    db,
    storage,
    emailStore,
    queryStore,
    userStore,
    settingsStore,
    blobs,
    reviewer,
    jmapTransport,
    runtimeConfigHolder,
    app,
  };
}
