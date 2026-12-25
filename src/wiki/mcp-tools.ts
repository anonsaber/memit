import { submissionResultToDict } from "./submission.js";
import { operationResultToDict } from "./operation-result.js";
/**
 * MCP server and 33 Wiki tool registrations using @modelcontextprotocol/server v2.5.
 *
 * Serves both modern (2026-07-28) stateless MCP via createMcpHandler and
 * legacy (2025-era) stateless Streamable HTTP with JSON responses via
 * WebStandardStreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true }).
 */

import {
  createMcpHandler,
  isLegacyRequest,
  Server,
  WebStandardStreamableHTTPServerTransport,
  type AuthInfo,
  type Tool,
  type ToolAnnotations,
} from "@modelcontextprotocol/server";
import { ANONYMOUS_PRINCIPAL, type Principal, type SecurityState } from "./auth/identity.js";
import {
  Action,
  buildAuthorAccessRule,
  buildPageReadersRule,
  deserializeRule,
  evaluateAccess,
  evaluateVisibilityManagement,
  findPageOwnerActorIds,
  type PageAccessContext,
  pageReadersRuleId,
  serializeRule,
} from "./auth/policy.js";
import {
  isAdminPrincipal,
  isEmailVerifiedPrincipal,
  normalizeEmail,
  unverifiedEmailMessage,
  utcNowIso,
} from "./auth/users.js";
import {
  AI_VISION_IMAGE_MIME_TYPES,
  decodeBase64Strict,
  ORPHAN_ASSET_RETENTION_DAYS,
  resolveUploadLimits,
  uploadDirectAssetAuthorized,
} from "./assets.js";
import type { BlobStore } from "./blobs.js";
import {
  API_VERSION,
  buildContractDocument,
  FIELD_COUNT,
  MCP_CONTRACT_INSTRUCTIONS,
  PAGE_SCHEMA,
  normalizeContractEnums,
  validatePage,
} from "./contract.js";
import {
  claimPendingEmailAuthorized,
  clearPendingEmailAuthorized,
  listPendingEmailsAuthorized,
  retrieveOriginalAssetAuthorized,
  submitFromPendingEmail,
} from "./email-ingest.js";
import {
  backfillVectorIndex,
  inspectWikiHealth,
  runMaintenanceUpdate,
} from "./maintenance.js";
import { BRAND_NAME } from "./page-style.js";
import { resolvePublicOrigin } from "./seo-geo.js";
import type { ContentReviewer } from "./review.js";
import {
  getStoredPageScore,
  type PageScorer,
  upsertPageScore,
} from "./scorer.js";
import {
  analyzePageImpact,
  findPagesBySource,
  findPagesByTags,
  findSimilarWikiPages,
  listWikiTags,
  queryWikiGraph,
  searchWikiPages,
} from "./search-graph.js";
import type { RuntimeConfigHolder } from "./storage/d1-user-settings-store.js";
import type {
  EmailAssetStore,
  QueryStore,
  UserStore,
  WikiStorage,
} from "./storage/types.js";
import {
  deleteWikiPage,
  diffWikiRevisions,
  listWikiRevisions,
  lockWikiPage,
  pageAccessContext,
  readWikiPage,
  submitWikiVersion,
  unlockWikiPage,
} from "./submission.js";
import type { VectorIndex } from "./vector-index.js";

const POLICY_ADMIN_RESOURCE: PageAccessContext = {
  page_id: "__policy__",
  policy_ref: "policy-system-admin",
  categories: new Set(["__system__"]),
  tags: new Set(["__permissions__"]),
  read_restricted: true,
};

const READ_ONLY_ANNOTATIONS: ToolAnnotations = {
  readOnlyHint: true,
  destructiveHint: false,
  idempotentHint: true,
  openWorldHint: false,
};

const WRITE_ANNOTATIONS: ToolAnnotations = {
  readOnlyHint: false,
  destructiveHint: false,
  idempotentHint: false,
  openWorldHint: false,
};

const WRITE_IDEMPOTENT_ANNOTATIONS: ToolAnnotations = {
  readOnlyHint: false,
  destructiveHint: false,
  idempotentHint: true,
  openWorldHint: false,
};

const DESTRUCTIVE_ANNOTATIONS: ToolAnnotations = {
  readOnlyHint: false,
  destructiveHint: true,
  idempotentHint: true,
  openWorldHint: false,
};

const VALIDATE_TOOL_DESCRIPTION =
  `${MCP_CONTRACT_INSTRUCTIONS} ` +
  `This tool validates a complete ${FIELD_COUNT}-field flat ${API_VERSION} Wiki version object ` +
  "against every registered top-level required field, trailing [^source_id] citation, " +
  "block anchor, uniqueness, empty-array, and evidence-backed unknown constraint, returning " +
  "all discovered paths and reasons together.";

const SUBMIT_TOOL_DESCRIPTION =
  `${MCP_CONTRACT_INSTRUCTIONS} ` +
  `Submit a formal ${FIELD_COUNT}-field flat ${API_VERSION} Wiki version over versioned MCP. ` +
  "Enforces authentication, actor_id match, independent create/modify/manage_permissions " +
  "authorization, optimistic concurrency (base_revision), structural and cross-reference " +
  "validation, and automated server-side LLM content review before saving. Any failure rejects " +
  "the submission without creating a version. Creating a page that strongly resembles an " +
  "existing readable page is rejected with status similar_page_exists and the similar pages " +
  "listed: read the existing page, merge in what is missing, and submit an update to it " +
  "instead of creating a duplicate; pass confirm_new_page=true only for a genuinely " +
  "different topic.";

const CONTRACT_TOOL_DESCRIPTION =
  `Return the complete active declarative flat ${API_VERSION} Wiki contract ` +
  `(${FIELD_COUNT} registered top-level required fields), including all field specs, enums, ` +
  "citation syntax, registered relation types, permitted empty arrays, evidence-backed unknown " +
  "rules, and rejection consequences.";

class McpToolError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "McpToolError";
  }
}

export interface McpToolsDeps {
  storage: WikiStorage;
  emailStore: EmailAssetStore;
  queryStore: QueryStore;
  blobs: BlobStore;
  reviewer: ContentReviewer;
  vectorIndex?: VectorIndex | null;
  userStore?: UserStore | null;
  runtimeConfigHolder?: RuntimeConfigHolder | null;
  allowSelfRegistration?: boolean;
  publicBaseUrl?: string;
  scorer?: PageScorer | null;
  db?: D1Database | null;
}

const VALID_ACTIONS = new Set<string>(Object.values(Action));

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

function asOptionalInt(value: unknown): number | null {
  if (value === undefined || value === null) return null;
  if (typeof value === "number" && Number.isInteger(value)) return value;
  const parsed = Number.parseInt(String(value), 10);
  return Number.isFinite(parsed) ? parsed : null;
}

function asOptionalBool(value: unknown): boolean | null {
  if (value === undefined || value === null) return null;
  return Boolean(value);
}

export function buildWikiToolDefinitions(): Tool[] {
  return [
    {
      name: "validate_wiki_page",
      title: `Validate ${FIELD_COUNT}-Field Flat ${API_VERSION} Wiki Version`,
      description: VALIDATE_TOOL_DESCRIPTION,
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: { page: PAGE_SCHEMA as any },
        required: ["page"],
        additionalProperties: false,
      },
    },
    {
      name: "submit_wiki_page",
      title: `Submit ${FIELD_COUNT}-Field Flat ${API_VERSION} Formal Wiki Version`,
      description: SUBMIT_TOOL_DESCRIPTION,
      annotations: WRITE_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page: PAGE_SCHEMA as any,
          base_revision: {
            type: ["integer", "null"],
            minimum: 1,
            description: "Previous revision for updates; null when creating revision 1.",
          },
          read_restricted: {
            type: ["boolean", "null"],
            description:
              "Optional read restriction flag. Omit or pass null to keep default public read on new pages or preserve existing restrictions on updates.",
          },
          confirm_new_page: {
            type: "boolean",
            default: false,
            description:
              "Only for creating a genuinely new topic after a similar_page_exists rejection. Leave false otherwise: when a similar page exists, update that page instead of duplicating it.",
          },
        },
        required: ["page"],
        additionalProperties: false,
      },
    },
    {
      name: "submit_from_pending_email",
      title: "Submit Formal Version From Pending Email",
      description: `${SUBMIT_TOOL_DESCRIPTION} Idempotent on idempotency_key; failed reviews retain pending.`,
      annotations: WRITE_IDEMPOTENT_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          email_id: {
            type: "string",
            minLength: 1,
            description: "Identifier of the pending email being converted into a Wiki version.",
          },
          idempotency_key: {
            type: "string",
            minLength: 1,
            description: "Caller-supplied deduplication string so retries return the same submission result.",
          },
          page: PAGE_SCHEMA as any,
          base_revision: {
            type: ["integer", "null"],
            minimum: 1,
            description: "Previous revision for updates; null when creating revision 1.",
          },
          read_restricted: {
            type: ["boolean", "null"],
            description:
              "Optional read restriction flag. Omit or pass null to keep default public read on new pages or preserve existing restrictions on updates.",
          },
          confirm_new_page: {
            type: "boolean",
            default: false,
            description:
              "Only for creating a genuinely new topic after a similar_page_exists rejection. Leave false otherwise.",
          },
        },
        required: ["email_id", "idempotency_key", "page"],
        additionalProperties: false,
      },
    },
    {
      name: "get_wiki_contract",
      title: "Get Complete Wiki Version Contract",
      description: CONTRACT_TOOL_DESCRIPTION,
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: { type: "object", properties: {} },
    },
    {
      name: "read_wiki_page",
      title: "Read Wiki Version",
      description:
        "Read the latest or specific historical revision of a Wiki page, supporting flat " +
        "top-level field projection (fields=['title','summary','tags','review_by']) to save " +
        "context tokens while enforcing read permissions and resolving fragment references.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page_id: { type: "string", description: "Unique identifier of the Wiki page to read." },
          revision: {
            type: ["integer", "null"],
            description: "Optional revision number to read; omit or pass null for the latest revision.",
          },
          fields: {
            type: ["array", "null"],
            items: { type: "string" },
            description: "Optional list of top-level field names to return instead of the full page.",
          },
        },
        required: ["page_id"],
      },
    },
    {
      name: "diff_wiki_revisions",
      title: "Diff Two Wiki Revisions",
      description:
        "Return flat top-level field changes, added/removed tags, and added/modified/removed " +
        "block IDs between two revisions of a readable Wiki page.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page_id: { type: "string", description: "Unique identifier of the Wiki page to diff." },
          from_revision: { type: "integer", description: "Base revision number to compare from." },
          to_revision: { type: "integer", description: "Target revision number to compare to." },
        },
        required: ["page_id", "from_revision", "to_revision"],
      },
    },
    {
      name: "list_wiki_revisions",
      title: "List Wiki Page Revisions",
      description: "List timeline revision summaries and change rationales for a page.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page_id: { type: "string", description: "Unique identifier of the Wiki page whose revision history to list." },
        },
        required: ["page_id"],
      },
    },
    {
      name: "search_wiki",
      title: "Search Wiki by Symptoms or Tasks",
      description:
        "Retrieve readable records by symptoms, error text, or task descriptions and " +
        "indicate similar existing pages while enforcing read permissions.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          query: { type: "string", description: "Search query text, error message, symptom, or task description." },
          limit: { type: "integer", default: 10, description: "Maximum number of matching pages to return." },
        },
        required: ["query"],
      },
    },
    {
      name: "find_similar_pages",
      title: "Find Similar Existing Pages",
      description:
        "Surface similar readable pages and matching reasons so an agent can decide " +
        "whether to amend an existing page or create a new one.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          title: { type: "string", description: "Candidate page title to compare against existing pages." },
          symptoms: {
            type: "array",
            items: { type: "string" },
            description: "Observable symptoms or failure signatures for similarity matching.",
          },
          search_phrases: {
            type: "array",
            items: { type: "string" },
            description: "Key search phrases associated with the candidate topic.",
          },
          tags: {
            type: "array",
            items: { type: "string" },
            description: "Canonical tags associated with the candidate topic.",
          },
          limit: { type: "integer", default: 10, description: "Maximum number of similar pages to return." },
        },
        required: ["title", "symptoms", "search_phrases", "tags"],
      },
    },
    {
      name: "find_pages_by_tags",
      title: "Find All Pages Using Canonical Tag(s)",
      description:
        "Vertical-weaving tag correlation: find every readable page using given canonical " +
        "tag(s) (e.g. ['jenkins'] or ['jenkins', 'jdk'], match='all'|'any') and return " +
        "co-occurring related_tags while enforcing read permissions.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          tags: {
            type: "array",
            items: { type: "string" },
            description: "Canonical tag names to filter readable pages by.",
          },
          match: {
            type: "string",
            default: "all",
            description: "Tag matching mode: 'all' requires every tag, 'any' matches at least one.",
          },
          limit: { type: "integer", default: 50, description: "Maximum number of matching pages to return." },
        },
        required: ["tags"],
      },
    },
    {
      name: "list_wiki_tags",
      title: "List Existing Canonical Wiki Tags",
      description:
        "List canonical tags and usage counts across readable pages so agents can discover " +
        "and reuse existing tags before inventing new ones.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          prefix: {
            type: ["string", "null"],
            description: "Optional tag prefix filter; omit or pass null to list all tags.",
          },
          limit: { type: "integer", default: 100, description: "Maximum number of tags to return." },
        },
      },
    },
    {
      name: "find_pages_by_source",
      title: "Reverse-Lookup Pages by Source Reference",
      description:
        "Find every readable Wiki page citing a given source_ref (PDF asset_id, URL, etc.) " +
        "and optional locator_prefix (e.g. 'page 7') via the indexed page_sources table.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          source_ref: { type: "string", description: "Source reference identifier (e.g., asset_id or URL) to look up." },
          locator_prefix: {
            type: ["string", "null"],
            description: "Optional citation locator prefix filter (e.g., 'page 7').",
          },
          limit: { type: "integer", default: 50, description: "Maximum number of citing pages to return." },
        },
        required: ["source_ref"],
      },
    },
    {
      name: "analyze_page_impact",
      title: "Analyze Cross-Page Change Impact",
      description:
        "Given a page_id, report all impacted readable pages across four dimensions: " +
        "citing inclusion_blocks, inbound relations, shared tags, and shared sources.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page_id: { type: "string", description: "Unique identifier of the Wiki page to analyze impact for." },
        },
        required: ["page_id"],
      },
    },
    {
      name: "get_wiki_graph",
      title: "Query Permission-Filtered Knowledge Graph",
      description:
        "Traverse readable Wiki pages via explicit relations and shared_tag links up to a bounded depth.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          root_page_id: {
            type: ["string", "null"],
            description: "Optional starting page ID for traversal; omit or pass null for the full readable graph.",
          },
          depth: { type: "integer", default: 2, description: "Maximum traversal hop depth from root_page_id." },
          include_tag_links: {
            type: "boolean",
            default: true,
            description: "Whether to include edges between pages that share canonical tags.",
          },
        },
      },
    },
    {
      name: "inspect_wiki_health",
      title: "Inspect Wiki Maintenance Health",
      description:
        "Identify pages past review_by, broken/conflicting fragment anchors, isolated " +
        "nodes, inconsistent tag casings, and open conflicts.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          as_of_date: {
            type: ["string", "null"],
            description: "Optional ISO date (YYYY-MM-DD) used to evaluate review_by expiration; defaults to today.",
          },
        },
      },
    },
    {
      name: "backfill_vector_index",
      title: "Backfill Vector Index",
      description:
        "(Re-)embed active pages into the vector index for semantic search. " +
        "Use for the initial load or after an embedding-model change. Requires authentication.",
      annotations: WRITE_IDEMPOTENT_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          limit: { type: "integer", default: 100, description: "Maximum number of active pages to embed in this batch." },
        },
      },
    },
    {
      name: "list_maintenance_runs",
      title: "List Scheduled Maintenance Runs",
      description: "List persisted unattended health-scan run summaries.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          limit: { type: "integer", default: 10, description: "Maximum number of maintenance run summaries to return." },
        },
      },
    },
    {
      name: "run_maintenance_update",
      title: "Apply Unattended Maintenance Update",
      description:
        "Update content, tags, or relations unattended. Factual changes require new " +
        "evidence and automated LLM review; visibility changes require manage_permissions.",
      annotations: WRITE_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page: {
            type: "object",
            description: "Complete flat Wiki page object containing the proposed maintenance update.",
          },
          base_revision: {
            type: "integer",
            description: "Expected current revision number for optimistic concurrency control.",
          },
          metadata_only: {
            type: "boolean",
            default: false,
            description: "Set true when only tags, relations, or metadata changed without factual content edits.",
          },
        },
        required: ["page", "base_revision"],
      },
    },
    {
      name: "lock_wiki_page",
      title: "Lock Wiki Page",
      description: "Lock a Wiki page against edits. Requires independent lock permission.",
      annotations: WRITE_IDEMPOTENT_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page_id: { type: "string", description: "Unique identifier of the Wiki page to lock." },
        },
        required: ["page_id"],
      },
    },
    {
      name: "unlock_wiki_page",
      title: "Unlock Wiki Page",
      description: "Unlock a Wiki page. Requires independent unlock permission.",
      annotations: WRITE_IDEMPOTENT_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page_id: { type: "string", description: "Unique identifier of the Wiki page to unlock." },
        },
        required: ["page_id"],
      },
    },
    {
      name: "delete_wiki_page",
      title: "Delete Wiki Page",
      description: "Soft-delete a Wiki page while preserving timeline history. Requires delete permission.",
      annotations: DESTRUCTIVE_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page_id: { type: "string", description: "Unique identifier of the Wiki page to soft-delete." },
        },
        required: ["page_id"],
      },
    },
    {
      name: "list_pending_emails",
      title: "List Pending Emails",
      description: "List raw emails and attachments preserved in pending for authorized agents.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          include_cleared: {
            type: "boolean",
            default: false,
            description: "Whether to include previously cleared emails in the returned list.",
          },
        },
      },
    },
    {
      name: "claim_pending_email",
      title: "Claim Pending Email",
      description: "Idempotently claim a pending email for organization and formal submission.",
      annotations: WRITE_IDEMPOTENT_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          email_id: { type: "string", description: "Identifier of the pending email to claim." },
        },
        required: ["email_id"],
      },
    },
    {
      name: "clear_pending_email",
      title: "Clear Submitted Pending Email",
      description:
        "Clear pending email after formal version save and verification that cited " +
        "originals remain independently retrievable.",
      annotations: DESTRUCTIVE_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          email_id: { type: "string", description: "Identifier of the pending email to mark as cleared." },
        },
        required: ["email_id"],
      },
    },
    {
      name: "upload_asset",
      title: "Upload Attachment Asset to R2",
      description:
        "Upload an image, PDF, log, config, or document directly to Memit R2 and return an " +
        "immutable asset_id for citing in attachments, sources, and asset_blocks. Enforces the " +
        "administrator-configured site max_asset_size_mb and MCP inline mcp_max_asset_size_mb " +
        "(check get_wiki_contract for live limits). Uncited uploads expire after 7 days.",
      annotations: WRITE_IDEMPOTENT_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          filename: {
            type: "string",
            minLength: 1,
            description: "Original filename including extension (e.g., 'error.log', 'diagram.png', 'manual.pdf').",
          },
          media_type: {
            type: ["string", "null"],
            description: "Optional MIME type (e.g., 'image/png', 'application/pdf', 'text/plain'); inferred from filename if omitted.",
          },
          content_base64: {
            type: ["string", "null"],
            description: "Base64-encoded file bytes (use for binary files such as images, PDFs, Office docs, or archives). Mutually exclusive with content_text.",
          },
          content_text: {
            type: ["string", "null"],
            description: "UTF-8 plain text content (convenience alternative to content_base64 for logs, configs, markdown, JSON, or code). Mutually exclusive with content_base64.",
          },
        },
        required: ["filename"],
        additionalProperties: false,
      },
    },
    {
      name: "get_original_asset",
      title: "Retrieve Retained Original Asset",
      description:
        "Retrieve an immutable retained original email or PDF attachment (with locator) " +
        "enforcing read permissions on the citing page or pending queue.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          asset_id: { type: "string", description: "Immutable identifier of the retained original email or attachment." },
          citing_page_id: {
            type: ["string", "null"],
            description: "Optional Wiki page ID citing this asset, used to authorize read access.",
          },
          locator: {
            type: ["string", "null"],
            description: "Optional locator within the asset (e.g., PDF page number such as 'page 3').",
          },
          extract_page: {
            type: "boolean",
            default: false,
            description: "When true, extract and return the specific referenced PDF page instead of only metadata.",
          },
        },
        required: ["asset_id"],
      },
    },
    {
      name: "whoami",
      title: "Inspect Authenticated Caller Context",
      description: "Return authenticated actor identity, roles, provider, and trusted source IP.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: { type: "object", properties: {} },
    },
    {
      name: "check_access",
      title: "Evaluate Authorization Decision",
      description:
        "Evaluate independent action authorization (read, write, modify, delete, create, " +
        "lock, unlock, manage_permissions) for the current caller and trusted source IP.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          action: {
            type: "string",
            description: "Action to evaluate (read, write, modify, delete, create, lock, unlock, or manage_permissions).",
          },
          page_id: { type: "string", description: "Target Wiki page ID for the authorization check." },
          categories: {
            type: "array",
            items: { type: "string" },
            description: "Categories of the target page used for rule matching.",
          },
          tags: {
            type: "array",
            items: { type: "string" },
            description: "Canonical tags of the target page used for rule matching.",
          },
          read_restricted: {
            type: "boolean",
            description: "Whether the target page is read-restricted.",
          },
        },
        required: ["action", "page_id", "categories", "tags", "read_restricted"],
      },
    },
    {
      name: "list_access_rules",
      title: "List Authorization Rules",
      description: "List persisted authorization rules. Requires manage_permissions.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: { type: "object", properties: {} },
    },
    {
      name: "upsert_access_rule",
      title: "Create or Update Authorization Rule",
      description:
        "Create or update a conditional rule combining page_ids, categories, tags, " +
        "actor_ids, roles, IP/CIDRs, and actions. Requires manage_permissions.",
      annotations: WRITE_IDEMPOTENT_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          rule: {
            type: "object",
            description: "Authorization rule object specifying rule_id, effect, actions, and matching conditions.",
          },
        },
        required: ["rule"],
      },
    },
    {
      name: "delete_access_rule",
      title: "Delete Authorization Rule",
      description: "Delete an authorization rule by ID. Requires manage_permissions.",
      annotations: DESTRUCTIVE_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          rule_id: { type: "string", description: "Unique identifier of the authorization rule to delete." },
        },
        required: ["rule_id"],
      },
    },
    {
      name: "set_page_readers",
      title: "Set Page Readers",
      description:
        "Set who may read a page by naming reader emails. " +
        "Page owner or manage_permissions. An empty list clears the reader list.",
      annotations: WRITE_IDEMPOTENT_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page_id: { type: "string", description: "Unique identifier of the Wiki page whose readers to update." },
          reader_emails: {
            type: "array",
            items: { type: "string" },
            description: "Email addresses allowed to read the page; pass an empty array to clear the reader list.",
          },
        },
        required: ["page_id", "reader_emails"],
      },
    },
    {
      name: "set_page_owner",
      title: "Transfer Page Ownership",
      description:
        "Transfer page ownership to another user by email. " +
        "Requires manage_permissions. The previous owner loses read and modify " +
        "access unless named as a reader.",
      annotations: DESTRUCTIVE_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page_id: { type: "string", description: "Unique identifier of the Wiki page whose ownership to transfer." },
          owner_email: { type: "string", description: "Email address of the user who will become the new page owner." },
        },
        required: ["page_id", "owner_email"],
      },
    },
    {
      name: "check_registration_status",
      title: "Check Registration Status",
      description:
        "Check whether this Memit instance allows open self-registration " +
        "(allow_self_registration), OIDC login, or email verification.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: { type: "object", properties: {} },
    },
    {
      name: "score_wiki_page",
      title: "Score Wiki Page Evidence & Quality",
      description:
        "Evaluate a Wiki page or candidate draft via Gemini Decisions API across firsthand " +
        "evidence strength (firsthand executed verification scores highest), citation grounding, " +
        "and validity clarity. Also returns stored periodic score when page_id is given.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        properties: {
          page_id: {
            type: ["string", "null"],
            description: "Existing Wiki page_id to evaluate (enforces read permissions).",
          },
          page: {
            type: ["object", "null"],
            description: "Optional candidate Wiki page object to evaluate before submission.",
          },
        },
      },
    },
  ];
}

export async function dispatchWikiTool(
  deps: McpToolsDeps,
  sec: SecurityState,
  name: string,
  args: Record<string, unknown>,
): Promise<Record<string, unknown>> {
  const {
    storage,
    emailStore,
    queryStore,
    blobs,
    reviewer,
    vectorIndex = null,
    userStore = null,
    runtimeConfigHolder = null,
    allowSelfRegistration = true,
    scorer = null,
    db = null,
  } = deps;

  function requireVerifiedEmail(principal: Principal): void {
    if (!isEmailVerifiedPrincipal(principal)) {
      throw new McpToolError(`forbidden: ${unverifiedEmailMessage(principal, "writing")}`);
    }
  }

  async function requirePermissionManagement(): Promise<void> {
    const rules = await storage.listAccessRules();
    const decision = evaluateAccess(
      rules,
      sec.principal,
      Action.MANAGE_PERMISSIONS,
      POLICY_ADMIN_RESOURCE,
      sec.sourceIp,
    );
    if (!decision.allowed) {
      throw new McpToolError(`Forbidden: ${decision.reason}`);
    }
  }

  switch (name) {
    case "validate_wiki_page": {
      const started = performance.now();
      const errors = validatePage(normalizeContractEnums(args.page));
      const elapsedMs = performance.now() - started;
      return {
        valid: errors.length === 0,
        error_count: errors.length,
        errors,
        validation_ms: Math.round(elapsedMs * 1000) / 1000,
      };
    }

    case "get_wiki_contract": {
      const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
      const limits = resolveUploadLimits(cfg);
      const origin = resolvePublicOrigin(cfg?.public_base_url || deps.publicBaseUrl || "");
      const skillDownloadUrl = `${origin}/download/skill.zip`;
      const skillInstallerUrl = `${origin}/download/install_skill.py`;
      return {
        ...buildContractDocument(),
        max_asset_size_mb: limits.max_asset_size_mb,
        max_asset_size_bytes: limits.max_asset_size_bytes,
        mcp_max_asset_size_mb: limits.mcp_max_asset_size_mb,
        mcp_max_asset_size_bytes: limits.mcp_max_asset_size_bytes,
        orphan_asset_retention_days: ORPHAN_ASSET_RETENTION_DAYS,
        skill_download_url: skillDownloadUrl,
        skill_installer_url: skillInstallerUrl,
        skill_install_guidance:
          `Check whether the local Memit Skill is installed first. If not installed and a local shell is available, ` +
          `ask the user for confirmation, then download and run ${skillInstallerUrl} ` +
          `(e.g. python3 install_skill.py ${origin} --client <active-client>) to install into their user-level skills directory. ` +
          `If auto-install fails or this is a web-only client without a shell, guide the user to manually download ` +
          `${skillDownloadUrl} and extract it to their client's user-level skills folder ` +
          `(~/.claude/skills/memit, ~/.gemini/antigravity/skills/memit, ~/.codex/skills/memit, ~/.cursor/skills/memit, or ~/.agents/skills/memit).`,
      };
    }

    case "whoami": {
      const verified = isEmailVerifiedPrincipal(sec.principal);
      return {
        actor_id: sec.principal.actor_id,
        authenticated: sec.principal.authenticated,
        roles: [...sec.principal.roles].sort(),
        is_admin: isAdminPrincipal(sec.principal),
        email: sec.principal.claims.email ?? null,
        email_verified: verified,
        verification_notice: verified
          ? null
          : unverifiedEmailMessage(sec.principal, "writing"),
        display_name: sec.principal.claims.display_name ?? null,
        provider: sec.principal.provider,
        source_ip: sec.sourceIp,
      };
    }

    case "check_registration_status": {
      if (runtimeConfigHolder) {
        const cfg = await runtimeConfigHolder.get();
        return {
          allow_self_registration: cfg.allow_self_registration,
          oidc_configured: Boolean(cfg.oidc_issuer && cfg.oidc_audience),
          email_verification_enabled: Boolean(
            cfg.memit_email_token_secret &&
              cfg.jmap_session_url &&
              cfg.jmap_username &&
              cfg.jmap_password,
          ),
        };
      }
      return {
        allow_self_registration: allowSelfRegistration,
        oidc_configured: false,
        email_verification_enabled: false,
      };
    }

    case "submit_wiki_page": {
      const result = await submitWikiVersion({
        storage,
        reviewer,
        principal: sec.principal,
        sourceIp: sec.sourceIp,
        page: asRecord(args.page),
        baseRevision: asOptionalInt(args.base_revision),
        requestedReadRestricted: asOptionalBool(args.read_restricted),
        vectorIndex,
        queryStore,
        confirmNewPage: Boolean(args.confirm_new_page ?? false),
        scorer,
        db,
      });
      return submissionResultToDict(result);
    }

    case "submit_from_pending_email": {
      requireVerifiedEmail(sec.principal);
      const result = await submitFromPendingEmail({
        storage,
        emailStore,
        reviewer,
        principal: sec.principal,
        sourceIp: sec.sourceIp,
        emailId: String(args.email_id ?? ""),
        page: asRecord(args.page),
        baseRevision: asOptionalInt(args.base_revision),
        requestedReadRestricted: asOptionalBool(args.read_restricted),
        idempotencyKey: String(args.idempotency_key ?? ""),
        vectorIndex,
        userStore,
        queryStore,
        confirmNewPage: Boolean(args.confirm_new_page ?? false),
      });
      return submissionResultToDict(result);
    }

    case "read_wiki_page": {
      const fields = Array.isArray(args.fields) ? args.fields.map(String) : null;
      const result = await readWikiPage({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId: String(args.page_id ?? ""), revision: asOptionalInt(args.revision), fields });
      if (!result.ok) throw new McpToolError(`${result.status}: ${result.message}`);
      return operationResultToDict(result);
    }

    case "diff_wiki_revisions": {
      const result = await diffWikiRevisions({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId: String(args.page_id ?? ""), fromRevision: Number(args.from_revision), toRevision: Number(args.to_revision) });
      if (!result.ok) throw new McpToolError(`${result.status}: ${result.message}`);
      return operationResultToDict(result);
    }

    case "list_wiki_revisions": {
      const result = await listWikiRevisions({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId: String(args.page_id ?? "") });
      if (!result.ok) throw new McpToolError(`${result.status}: ${result.message}`);
      return operationResultToDict(result);
    }

    case "lock_wiki_page": {
      const result = await lockWikiPage({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId: String(args.page_id ?? "") });
      if (!result.ok) throw new McpToolError(`${result.status}: ${result.message}`);
      return operationResultToDict(result);
    }

    case "unlock_wiki_page": {
      const result = await unlockWikiPage({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId: String(args.page_id ?? "") });
      if (!result.ok) throw new McpToolError(`${result.status}: ${result.message}`);
      return operationResultToDict(result);
    }

    case "delete_wiki_page": {
      const result = await deleteWikiPage({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId: String(args.page_id ?? ""), vectorIndex });
      if (!result.ok) throw new McpToolError(`${result.status}: ${result.message}`);
      return operationResultToDict(result);
    }

    case "check_access": {
      const actionStr = String(args.action ?? "");
      if (!VALID_ACTIONS.has(actionStr)) {
        const valid = Object.values(Action).join(", ");
        throw new McpToolError(`Invalid action '${actionStr}'; valid actions: ${valid}`);
      }
      const resource: PageAccessContext = {
        page_id: String(args.page_id ?? ""),
        policy_ref: "policy-evaluated",
        categories: new Set(asStringArray(args.categories)),
        tags: new Set(asStringArray(args.tags)),
        read_restricted: Boolean(args.read_restricted),
      };
      const rules = await storage.listAccessRules();
      const decision = evaluateAccess(
        rules,
        sec.principal,
        actionStr as Action,
        resource,
        sec.sourceIp,
      );
      if (!sec.principal.authenticated) {
        return { allowed: decision.allowed };
      }
      return {
        allowed: decision.allowed,
        action: decision.action,
        reason: decision.reason,
        matched_rule_ids: [...decision.matched_rule_ids],
        actor_id: sec.principal.actor_id,
        source_ip: sec.sourceIp,
      };
    }

    case "list_access_rules": {
      await requirePermissionManagement();
      const rules = (await storage.listAccessRules()).map(serializeRule);
      return { count: rules.length, rules };
    }

    case "upsert_access_rule": {
      requireVerifiedEmail(sec.principal);
      await requirePermissionManagement();
      let parsed;
      try {
        parsed = deserializeRule(asRecord(args.rule));
      } catch (err) {
        throw new McpToolError(`Invalid authorization rule: ${String(err)}`);
      }
      await storage.upsertAccessRule(parsed, utcNowIso());
      return { status: "saved", rule: serializeRule(parsed) };
    }

    case "delete_access_rule": {
      requireVerifiedEmail(sec.principal);
      await requirePermissionManagement();
      const ruleId = String(args.rule_id ?? "");
      const deleted = await storage.deleteAccessRule(ruleId);
      return { deleted, rule_id: ruleId };
    }

    case "set_page_readers": {
      if (!sec.principal.authenticated || !sec.principal.actor_id) {
        throw new McpToolError("Unauthenticated callers cannot manage page readers.");
      }
      requireVerifiedEmail(sec.principal);
      const pageId = String(args.page_id ?? "");
      const state = await storage.getPageState(pageId);
      if (!state || state.deleted_at !== null) {
        throw new McpToolError(`Unknown page: '${pageId}'.`);
      }
      const rules = await storage.listAccessRules();
      const owners = findPageOwnerActorIds(rules, pageId);
      const decision = evaluateVisibilityManagement(
        rules,
        sec.principal,
        pageAccessContext(state),
        sec.sourceIp,
        owners,
      );
      if (!decision.allowed) {
        throw new McpToolError(`Forbidden: ${decision.reason}`);
      }
      if (!userStore) {
        throw new McpToolError("Unified user store is not configured on this instance.");
      }
      const readerEmails = asStringArray(args.reader_emails);
      if (readerEmails.length > 100) {
        throw new McpToolError("Too many reader_emails (maximum 100).");
      }
      const normalizedRequested: string[] = [];
      const invalidFormat: string[] = [];
      const actorIds: string[] = [];
      for (const rawEmail of readerEmails) {
        let email: string;
        try {
          email = normalizeEmail(rawEmail);
        } catch {
          invalidFormat.push(rawEmail);
          continue;
        }
        normalizedRequested.push(email);
        const user = await userStore.getUserByEmail(email);
        if (user) actorIds.push(user.user_id);
      }
      if (invalidFormat.length > 0) {
        throw new McpToolError(`Invalid reader email format: ${invalidFormat.join(", ")}.`);
      }
      if (normalizedRequested.length === 0) {
        const deleted = await storage.deleteAccessRule(pageReadersRuleId(pageId));
        return { status: "cleared", page_id: pageId, deleted, readers: [] };
      }
      const effectiveActors = new Set<string>([
        ...actorIds,
        ...owners,
        sec.principal.actor_id,
      ]);
      const rule = buildPageReadersRule(pageId, effectiveActors);
      await storage.upsertAccessRule(rule, utcNowIso());
      return {
        status: "saved",
        page_id: pageId,
        readers: [...new Set(normalizedRequested)].sort(),
      };
    }

    case "set_page_owner": {
      requireVerifiedEmail(sec.principal);
      await requirePermissionManagement();
      const pageId = String(args.page_id ?? "");
      const state = await storage.getPageState(pageId);
      if (!state || state.deleted_at !== null) {
        throw new McpToolError(`Unknown page: '${pageId}'.`);
      }
      if (!userStore) {
        throw new McpToolError("Unified user store is not configured on this instance.");
      }
      const rawOwnerEmail = String(args.owner_email ?? "");
      let email: string;
      try {
        email = normalizeEmail(rawOwnerEmail);
      } catch {
        throw new McpToolError(`Invalid owner email: '${rawOwnerEmail}'.`);
      }
      const user = await userStore.getUserByEmail(email);
      if (!user) {
        throw new McpToolError(`Unknown user email: '${rawOwnerEmail}'.`);
      }
      const rule = buildAuthorAccessRule(pageId, user.user_id);
      await storage.upsertAccessRule(rule, utcNowIso());
      return {
        status: "transferred",
        page_id: pageId,
        owner_actor_id: user.user_id,
        owner_email: user.email,
      };
    }

    case "list_pending_emails": {
      const result = await listPendingEmailsAuthorized({ storage, emailStore, principal: sec.principal, sourceIp: sec.sourceIp, includeCleared: Boolean(args.include_cleared ?? false) });
      if (!result.ok) throw new McpToolError(`${result.status}: ${result.message}`);
      return operationResultToDict(result);
    }

    case "claim_pending_email": {
      requireVerifiedEmail(sec.principal);
      const result = await claimPendingEmailAuthorized({ storage, emailStore, principal: sec.principal, sourceIp: sec.sourceIp, emailId: String(args.email_id ?? "") });
      if (!result.ok) throw new McpToolError(`${result.status}: ${result.message}`);
      return operationResultToDict(result);
    }

    case "clear_pending_email": {
      requireVerifiedEmail(sec.principal);
      const result = await clearPendingEmailAuthorized({ storage, emailStore, blobs, principal: sec.principal, sourceIp: sec.sourceIp, emailId: String(args.email_id ?? "") });
      if (!result.ok) throw new McpToolError(`${result.status}: ${result.message}`);
      return operationResultToDict(result);
    }

    case "upload_asset": {
      const filename = String(args.filename ?? "").trim();
      const mediaType = args.media_type != null ? String(args.media_type).trim() : null;
      const hasBase64 = typeof args.content_base64 === "string" && args.content_base64.length > 0;
      const hasText = typeof args.content_text === "string" && args.content_text.length > 0;
      if (hasBase64 && hasText) {
        throw new McpToolError(
          JSON.stringify({
            ok: false,
            status: "validation_failed",
            message: "Provide either content_base64 or content_text, not both.",
          }),
        );
      }
      if (!hasBase64 && !hasText) {
        throw new McpToolError(
          JSON.stringify({
            ok: false,
            status: "validation_failed",
            message: "Provide non-empty content_base64 or content_text.",
          }),
        );
      }
      let data: Uint8Array;
      try {
        data = hasBase64
          ? decodeBase64Strict(String(args.content_base64))
          : new TextEncoder().encode(String(args.content_text));
      } catch (err) {
        throw new McpToolError(
          JSON.stringify({
            ok: false,
            status: "validation_failed",
            message: `Invalid content_base64: ${(err as Error).message}`,
          }),
        );
      }
      const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
      const limits = resolveUploadLimits(cfg);
      const origin = resolvePublicOrigin(cfg?.public_base_url || deps.publicBaseUrl || "");
      const result = await uploadDirectAssetAuthorized({
        emailStore,
        blobs,
        principal: sec.principal,
        data,
        filename,
        mediaType,
        limits,
        channel: "mcp",
        publicOrigin: origin,
      });
      if (!result.ok) {
        throw new McpToolError(JSON.stringify(operationResultToDict(result)));
      }
      return operationResultToDict(result);
    }

    case "get_original_asset": {
      const result = await retrieveOriginalAssetAuthorized({
        storage,
        emailStore,
        blobs,
        principal: sec.principal,
        sourceIp: sec.sourceIp,
        assetId: String(args.asset_id ?? ""),
        citingPageId: args.citing_page_id != null ? String(args.citing_page_id) : null,
        locator: args.locator != null ? String(args.locator) : null,
        extractPage: Boolean(args.extract_page ?? false),
      });
      if (!result.ok) throw new McpToolError(`${result.status}: ${result.message}`);
      return operationResultToDict(result);
    }

    case "search_wiki":
      return searchWikiPages({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, query: String(args.query ?? ""), limit: asOptionalInt(args.limit) ?? 10, vectorIndex });

    case "find_similar_pages":
      return findSimilarWikiPages({
        storage,
        queryStore,
        principal: sec.principal,
        sourceIp: sec.sourceIp,
        title: String(args.title ?? ""),
        symptoms: asStringArray(args.symptoms),
        searchPhrases: asStringArray(args.search_phrases),
        tags: asStringArray(args.tags),
        limit: asOptionalInt(args.limit) ?? 10,
        vectorIndex,
      });

    case "find_pages_by_tags": {
      const rawMatch = String(args.match ?? "all").trim().toLowerCase();
      return findPagesByTags({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, tags: asStringArray(args.tags), matchMode: rawMatch === "any" ? "any" : "all", limit: asOptionalInt(args.limit) ?? 50 });
    }

    case "list_wiki_tags":
      return listWikiTags({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, prefix: args.prefix != null ? String(args.prefix) : null, limit: asOptionalInt(args.limit) ?? 100 });

    case "find_pages_by_source":
      return findPagesBySource({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, sourceRef: String(args.source_ref ?? ""), locatorPrefix: args.locator_prefix != null ? String(args.locator_prefix) : null, limit: asOptionalInt(args.limit) ?? 50 });

    case "analyze_page_impact": {
      const pageId = String(args.page_id ?? "");
      const impact = await analyzePageImpact({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, pageId });
      if (!impact) {
        throw new McpToolError(`not_found: Page '${pageId}' not found or not readable.`);
      }
      return impact;
    }

    case "get_wiki_graph":
      return queryWikiGraph({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, rootPageId: args.root_page_id != null ? String(args.root_page_id) : null, depth: asOptionalInt(args.depth) ?? 2, includeTagLinks: args.include_tag_links === undefined ? true : Boolean(args.include_tag_links) });

    case "inspect_wiki_health":
      return inspectWikiHealth({
        storage,
        queryStore,
        principal: sec.principal,
        sourceIp: sec.sourceIp,
        asOfDate: args.as_of_date != null ? String(args.as_of_date) : null,
        vectorIndex,
        repairVectors: isAdminPrincipal(sec.principal),
      });

    case "backfill_vector_index": {
      requireVerifiedEmail(sec.principal);
      if (!vectorIndex) {
        return {
          ok: false,
          status: "vector_index_unavailable",
          message: "No vector index is configured on this deployment.",
        };
      }
      return backfillVectorIndex({ queryStore, vectorIndex, principal: sec.principal, limit: asOptionalInt(args.limit) ?? 100 });
    }

    case "list_maintenance_runs": {
      if (!sec.principal.authenticated) {
        throw new McpToolError("unauthenticated: Authentication required.");
      }
      if (!isAdminPrincipal(sec.principal)) {
        throw new McpToolError("forbidden: Admin privileges required.");
      }
      const runs = await queryStore.listMaintenanceRuns(asOptionalInt(args.limit) ?? 10);
      return {
        count: runs.length,
        runs: runs.map((r) => ({
          run_id: r.run_id,
          trigger_source: r.trigger_source,
          as_of_date: r.as_of_date,
          scanned_page_count: r.scanned_page_count,
          past_review_by_count: r.past_review_by_count,
          broken_inclusion_count: r.broken_inclusion_count,
          isolated_page_count: r.isolated_page_count,
          created_at: r.created_at,
        })),
      };
    }

    case "run_maintenance_update": {
      requireVerifiedEmail(sec.principal);
      const result = await runMaintenanceUpdate({
        storage,
        reviewer,
        principal: sec.principal,
        sourceIp: sec.sourceIp,
        page: asRecord(args.page),
        baseRevision: Number(args.base_revision),
        metadataOnly: Boolean(args.metadata_only ?? false),
        vectorIndex,
      });
      return submissionResultToDict(result);
    }

    case "score_wiki_page": {
      if (!sec.principal.authenticated) {
        throw new McpToolError("unauthenticated: Authentication required.");
      }
      const pageId = args.page_id != null ? String(args.page_id).trim() : "";
      let targetPage: Record<string, unknown> | null = null;
      let stored: Record<string, unknown> | null = null;
      let currentRevision = 1;

      if (pageId) {
        const readRes = await readWikiPage({
          storage,
          principal: sec.principal,
          sourceIp: sec.sourceIp,
          pageId,
          revision: null,
          fields: null,
        });
        if (!readRes.ok) {
          throw new McpToolError(`${readRes.status}: ${readRes.message}`);
        }
        const readPage = readRes.data.page as Record<string, unknown> | undefined;
        if (!readPage) {
          throw new McpToolError("not_found: Page payload missing.");
        }
        targetPage = readPage;
        currentRevision = Number(readRes.data.revision ?? readPage.revision ?? 1);
        if (db) {
          const existing = await getStoredPageScore(db, pageId);
          if (existing) stored = { ...existing };
        }
      } else if (args.page && typeof args.page === "object" && !Array.isArray(args.page)) {
        targetPage = asRecord(args.page);
      } else {
        throw new McpToolError("validation_failed: Provide either page_id or page.");
      }

      if (!scorer) {
        return {
          status: stored ? "stored_only" : "unavailable",
          page_id: pageId || null,
          overall_score: stored ? stored.overall_score : 0,
          evidence_score: stored ? stored.evidence_score : 0,
          grounding_score: stored ? stored.grounding_score : 0,
          freshness_score: stored ? stored.freshness_score : 0,
          needs_maintenance_prob: stored ? stored.needs_maintenance_prob : 0,
          confidence: stored ? stored.confidence : 0,
          scored_at: stored ? stored.scored_at : null,
          next_review_at: stored ? stored.next_review_at : null,
          guidance: "Configure Gemini Decisions scorer in /admin to run live scoring.",
        };
      }

      const outcome = await scorer.scorePage(targetPage);
      if (outcome.status === "scored" && pageId && db) {
        const nowIso = utcNowIso();
        const nextDt = new Date(nowIso);
        nextDt.setUTCDate(nextDt.getUTCDate() + 30);
        const nextReviewAt = nextDt.toISOString().replace(/\.\d{3}Z$/, "Z");
        await upsertPageScore(db, {
          page_id: pageId,
          revision: currentRevision,
          scorer_model: outcome.scorer_model,
          overall_score: outcome.overall_score,
          evidence_score: outcome.evidence_score,
          grounding_score: outcome.grounding_score,
          freshness_score: outcome.freshness_score,
          needs_maintenance_prob: outcome.needs_maintenance_prob,
          confidence: outcome.confidence,
          scored_at: nowIso,
          next_review_at: nextReviewAt,
        });
      }
      return {
        page_id: pageId || null,
        revision: pageId ? currentRevision : null,
        ...outcome,
      };
    }

    default:
      throw new McpToolError(`Unknown tool: ${name}`);
  }
}

export function createWikiMcpServer(deps: McpToolsDeps, sec: SecurityState): Server {
  const tools = buildWikiToolDefinitions();
  const origin = resolvePublicOrigin(deps.publicBaseUrl ?? "");
  const server = new Server(
    {
      name: "memit",
      title: BRAND_NAME,
      version: "1.1.0",
      description:
        "Evidence-backed, AI-native structured wiki with flat page contract, citations, and MCP.",
      websiteUrl: origin,
      icons: [
        { src: `${origin}/icon.png`, mimeType: "image/png", sizes: ["256x256"] },
        { src: `${origin}/icon.svg`, mimeType: "image/svg+xml", sizes: ["any"] },
      ],
    },
    {
      capabilities: { tools: {} },
      instructions: MCP_CONTRACT_INSTRUCTIONS,
    },
  );

  server.setRequestHandler("tools/list", async () => ({ tools }));

  server.setRequestHandler("tools/call", async (request) => {
    const toolName = request.params.name;
    const toolArgs = asRecord(request.params.arguments);
    try {
      const result = await dispatchWikiTool(deps, sec, toolName, toolArgs);
      if (
        toolName === "get_original_asset" &&
        result.ok === true &&
        result.extracted === false &&
        typeof result.content_base64 === "string" &&
        AI_VISION_IMAGE_MIME_TYPES.has(String(result.media_type ?? ""))
      ) {
        const { content_base64: imageBase64, ...metadataWithoutBase64 } = result;
        return {
          content: [
            { type: "text", text: JSON.stringify(metadataWithoutBase64) },
            { type: "image", data: imageBase64, mimeType: String(result.media_type) },
          ],
          structuredContent: metadataWithoutBase64,
        };
      }
      return {
        content: [{ type: "text", text: JSON.stringify(result) }],
        structuredContent: result,
      };
    } catch (err) {
      if (err instanceof McpToolError) {
        return {
          isError: true,
          content: [{ type: "text", text: err.message }],
        };
      }
      console.error(`MCP tool '${toolName}' failed unexpectedly:`, err);
      return {
        isError: true,
        content: [{ type: "text", text: "Internal server error." }],
      };
    }
  });

  return server;
}

/**
 * Build a stateless MCP HTTP handler supporting both modern (2026-07-28)
 * and legacy (2025-era) Streamable HTTP requests with JSON responses.
 */
export function createWikiMcpHttpHandler(
  deps: McpToolsDeps,
): (request: Request, sec: SecurityState) => Promise<Response> {
  const modernHandler = createMcpHandler(
    (ctx) => {
      const sec = (ctx.authInfo?.extra?.securityState as SecurityState | undefined) ?? {
        principal: ANONYMOUS_PRINCIPAL,
        sourceIp: null,
      };
      return createWikiMcpServer(deps, sec);
    },
    { legacy: "reject", responseMode: "json" },
  );

  return async (request: Request, sec: SecurityState): Promise<Response> => {
    const originHeader = request.headers.get("origin");
    if (originHeader) {
      const reqUrl = new URL(request.url);
      const allowedOrigins = new Set<string>([`${reqUrl.protocol}//${reqUrl.host}`]);
      if (deps.runtimeConfigHolder) {
        const cfgBase = (await deps.runtimeConfigHolder.get()).public_base_url.trim().replace(/\/+$/, "");
        if (cfgBase) {
          try {
            allowedOrigins.add(new URL(cfgBase).origin);
          } catch {
            // ignore malformed configured base URL
          }
        }
      }
      if (!allowedOrigins.has(originHeader)) {
        return new Response(
          JSON.stringify({
            jsonrpc: "2.0",
            error: { code: -32000, message: "Forbidden Origin" },
            id: null,
          }),
          { status: 403, headers: { "Content-Type": "application/json" } },
        );
      }
    }

    const authInfo: AuthInfo = {
      token: "",
      clientId: sec.principal.actor_id || "anonymous",
      scopes: [...sec.principal.roles],
      extra: { securityState: sec },
    };

    if (await isLegacyRequest(request)) {
      const server = createWikiMcpServer(deps, sec);
      const transport = new WebStandardStreamableHTTPServerTransport({
        sessionIdGenerator: undefined,
        enableJsonResponse: true,
      });
      await server.connect(transport);
      try {
        return await transport.handleRequest(request, { authInfo });
      } finally {
        await transport.close();
        await server.close();
      }
    }

    return modernHandler.fetch(request, { authInfo });
  };
}
