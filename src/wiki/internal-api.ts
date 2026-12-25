import { submissionResultToDict } from "./submission.js";
import { operationResultToDict } from "./operation-result.js";
/**
 * Internal HTTP Wiki API (/api/v1/*) connected to shared submission,
 * email ingestion, search/graph, maintenance, user, and admin pipelines.
 */

import { Hono, type Context } from "hono";
import {
  DEFAULT_MIN_PASSWORD_LENGTH,
  isAdminPrincipal,
  isEmailVerifiedPrincipal,
  normalizeEmail,
  resolveMinPasswordLength,
  unverifiedEmailMessage,
  utcNowIso,
} from "./auth/users.js";
import { type SecurityState } from "./auth/identity.js";
import { Action, evaluateAccess } from "./auth/policy.js";
import { buildEmailVerifiedHtml, buildPasswordResetFormHtml } from "./auth-pages.js";
import {
  buildFileTooLargeResult,
  resolveUploadLimits,
  sanitizeFilename,
  uploadDirectAssetAuthorized,
} from "./assets.js";
import type { BlobStore } from "./blobs.js";
import {
  ingestRawEmail,
  MAX_RAW_EMAIL_BYTES,
  PENDING_QUEUE_RESOURCE,
  retrieveOriginalAssetAuthorized,
  retrieveOriginalAssetBytesAuthorized,
} from "./email-ingest.js";
import {
  buildJmapMailSender,
  JmapMailError,
  type JmapMailSender,
  type JmapTransport,
} from "./jmap-mail.js";
import {
  backfillVectorIndex,
  inspectWikiHealth,
  runMaintenanceUpdate,
} from "./maintenance.js";
import {
  createMyOAuthClient,
  listMyOAuthClients,
  revokeMyOAuthClient,
} from "./oauth-service.js";
import type { PasswordBreachChecker } from "./password-breach.js";
import {
  type ContentReviewer,
  type HttpJsonPoster,
  testOpenAiConnection,
} from "./review.js";
import { testGeminiDecisionsConnection } from "./scorer.js";
import {
  analyzePageImpact,
  findPagesBySource,
  findPagesByTags,
  findSimilarWikiPages,
  listWikiTags,
  queryWikiGraph,
  searchWikiPages,
} from "./search-graph.js";
import {
  maskSecret,
  MAX_MAX_ASSET_SIZE_MB,
  MAX_MCP_MAX_ASSET_SIZE_MB,
  MIN_MAX_ASSET_SIZE_MB,
  MIN_MCP_MAX_ASSET_SIZE_MB,
  type RuntimeConfigHolder,
  type RuntimeSiteConfig,
} from "./storage/d1-user-settings-store.js";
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
  readWikiPage,
  submitWikiVersion,
  unlockWikiPage,
} from "./submission.js";
import {
  adminCreateUser,
  adminListUsers,
  adminUpdateUser,
  confirmPasswordReset,
  createMyMcpToken,
  getMyProfile,
  listMyTokens,
  loginLocalUser,
  registerLocalUser,
  requestPasswordReset,
  revokeMyToken,
  setMyPassword,
  setupInitialAdmin,
  verifyEmailAddress,
} from "./user-service.js";
import type { VectorIndex } from "./vector-index.js";

const MAX_JSON_BODY_BYTES = 2 * 1024 * 1024;

function isDisallowedServiceHost(hostname: string): boolean {
  const h = hostname.trim().toLowerCase().replace(/^\[|\]$/g, "");
  if (!h) return true;
  if (
    h === "localhost" ||
    h.endsWith(".localhost") ||
    h.endsWith(".local") ||
    h.endsWith(".internal") ||
    h === "metadata.google.internal"
  ) {
    return true;
  }
  // IPv4 literal check
  const ipv4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(h);
  if (ipv4) {
    const [a, b] = [Number(ipv4[1]), Number(ipv4[2])];
    if (
      a === 0 ||
      a === 10 ||
      a === 127 ||
      (a === 169 && b === 254) ||
      (a === 172 && b >= 16 && b <= 31) ||
      (a === 192 && b === 168) ||
      (a === 100 && b >= 64 && b <= 127)
    ) {
      return true;
    }
  }
  // IPv6 loopback, link-local, unique-local, unspecified, or IPv4-mapped
  if (
    h === "::" ||
    h === "::1" ||
    h.startsWith("fe80:") ||
    h.startsWith("fc") ||
    h.startsWith("fd") ||
    h.startsWith("::ffff:")
  ) {
    return true;
  }
  return false;
}

function validateSafeServiceUrl(raw: string, fieldName: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return `${fieldName} must be a valid URL.`;
  }
  if (parsed.protocol !== "https:") {
    return `${fieldName} must use https://.`;
  }
  if (parsed.username || parsed.password) {
    return `${fieldName} must not contain embedded credentials.`;
  }
  if (isDisallowedServiceHost(parsed.hostname)) {
    return `${fieldName} must not target localhost, private, or link-local addresses.`;
  }
  return null;
}

export const AUTH_HTML_HEADERS: Record<string, string> = {
  "X-Frame-Options": "DENY",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "Cache-Control": "no-store",
  "Content-Security-Policy":
    "default-src 'none'; style-src 'unsafe-inline'; " +
    "script-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
};

export interface AppVariables {
  security: SecurityState;
}

export interface InternalApiDeps {
  storage: WikiStorage;
  emailStore: EmailAssetStore;
  queryStore: QueryStore;
  blobs: BlobStore;
  reviewer: ContentReviewer;
  vectorIndex?: VectorIndex | null;
  userStore?: UserStore | null;
  bootstrapAdminEmails?: readonly string[];
  allowSelfRegistration?: boolean;
  minPasswordLength?: number;
  breachChecker?: PasswordBreachChecker | null;
  mailer?: JmapMailSender | null;
  emailTokenSecret?: string;
  publicBaseUrl?: string;
  allowedEmailSenders?: readonly string[];
  runtimeConfigHolder?: RuntimeConfigHolder | null;
  llmTestPoster?: HttpJsonPoster | null;
  jmapTransport?: JmapTransport | null;
}

type AppContext = Context<{ Variables: AppVariables }>;

export function buildInternalApiApp(deps: InternalApiDeps): Hono<{ Variables: AppVariables }> {
  const api = new Hono<{ Variables: AppVariables }>();
  const {
    storage,
    emailStore,
    queryStore,
    blobs,
    reviewer,
    vectorIndex = null,
    userStore = null,
    bootstrapAdminEmails = [],
    allowSelfRegistration = true,
    minPasswordLength = DEFAULT_MIN_PASSWORD_LENGTH,
    breachChecker = null,
    mailer = null,
    emailTokenSecret = "",
    publicBaseUrl = "",
    allowedEmailSenders = [],
    runtimeConfigHolder = null,
    llmTestPoster = null,
    jmapTransport = null,
  } = deps;

  const cleanPublicBase = publicBaseUrl.trim().replace(/\/+$/, "");

  async function effectiveMailer(): Promise<JmapMailSender | null> {
    if (runtimeConfigHolder && jmapTransport) {
      const cfg = await runtimeConfigHolder.get();
      const dynamicMailer = buildJmapMailSender({
        sessionUrl: cfg.jmap_session_url,
        username: cfg.jmap_username,
        password: cfg.jmap_password,
        fromEmail: cfg.jmap_from_email || undefined,
        transport: jmapTransport,
      });
      if (dynamicMailer) return dynamicMailer;
    }
    return mailer;
  }

  function serializeAdminSettings(cfg: RuntimeSiteConfig, base: string): Record<string, unknown> {
    const limits = resolveUploadLimits(cfg);
    return {
      ok: true,
      llm_base_url: cfg.llm_base_url,
      llm_model: cfg.llm_model,
      llm_api_key_configured: Boolean(cfg.llm_api_key),
      llm_api_key_masked: maskSecret(cfg.llm_api_key),
      llm_api_key_source: cfg.llm_api_key_source,
      allow_self_registration: cfg.allow_self_registration,
      email_allowed_senders: cfg.email_allowed_senders.join(","),
      public_base_url: cfg.public_base_url,
      max_asset_size_mb: cfg.max_asset_size_mb,
      max_asset_size_bytes: limits.max_asset_size_bytes,
      mcp_max_asset_size_mb: cfg.mcp_max_asset_size_mb,
      mcp_max_asset_size_bytes: limits.mcp_max_asset_size_bytes,
      memit_email_token_secret_configured: Boolean(cfg.memit_email_token_secret),
      memit_email_token_secret_masked: maskSecret(cfg.memit_email_token_secret),
      memit_email_token_secret_source: cfg.memit_email_token_secret_source,
      jmap_session_url: cfg.jmap_session_url,
      jmap_username: cfg.jmap_username,
      jmap_password_configured: Boolean(cfg.jmap_password),
      jmap_password_masked: maskSecret(cfg.jmap_password),
      jmap_password_source: cfg.jmap_password_source,
      jmap_from_email: cfg.jmap_from_email,
      password_min_length: cfg.password_min_length,
      force_https_redirect: cfg.force_https_redirect,
      oidc_issuer: cfg.oidc_issuer,
      oidc_audience: cfg.oidc_audience,
      oidc_jwks_url: cfg.oidc_jwks_url,
      oidc_algorithms: cfg.oidc_algorithms.join(","),
      oidc_actor_claim: cfg.oidc_actor_claim,
      oidc_roles_claim: cfg.oidc_roles_claim,
      oidc_provider_name: cfg.oidc_provider_name,
      scorer_base_url: cfg.scorer_base_url,
      scorer_model: cfg.scorer_model,
      scorer_api_key_configured: Boolean(cfg.scorer_api_key),
      scorer_api_key_masked: maskSecret(cfg.scorer_api_key),
      scorer_api_key_source: cfg.scorer_api_key_source,
      scorer_batch_size: cfg.scorer_batch_size,
      mcp_endpoint: `${base}/mcp`,
      skill_download_url: `${base}/download/skill.zip`,
    };
  }

  function requestBaseUrl(c: AppContext): string {
    const liveBase = runtimeConfigHolder
      ? runtimeConfigHolder.current.public_base_url
      : cleanPublicBase;
    if (liveBase) return liveBase;
    const url = new URL(c.req.url);
    return `${url.protocol}//${url.host}`;
  }

  async function readBoundedBody(c: AppContext, maxBytes: number): Promise<Uint8Array | Response> {
    const rawCl = (c.req.header("content-length") ?? "").trim();
    if (rawCl) {
      const parsed = Number.parseInt(rawCl, 10);
      if (Number.isFinite(parsed) && parsed > maxBytes) {
        return c.json(
          { ok: false, status: "payload_too_large", message: "Request body too large." },
          413,
        );
      }
    }
    const buf = new Uint8Array(await c.req.arrayBuffer());
    if (buf.byteLength > maxBytes) {
      return c.json(
        { ok: false, status: "payload_too_large", message: "Request body too large." },
        413,
      );
    }
    return buf;
  }

  async function readJsonDict(c: AppContext): Promise<Record<string, unknown> | Response> {
    const raw = await readBoundedBody(c, MAX_JSON_BODY_BYTES);
    if (raw instanceof Response) return raw;
    let body: unknown;
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(raw);
      body = JSON.parse(text);
    } catch (err) {
      return c.json(
        { ok: false, status: "validation_failed", message: `Invalid JSON: ${String(err)}` },
        400,
      );
    }
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      return c.json(
        { ok: false, status: "validation_failed", message: "Body must be a JSON object." },
        400,
      );
    }
    return body as Record<string, unknown>;
  }

  function noUserStoreResp(c: AppContext): Response {
    return c.json(
      {
        ok: false,
        status: "user_store_unavailable",
        message: "Unified user store is not configured on this instance.",
      },
      503,
    );
  }

  function requireAdmin(c: AppContext): Response | null {
    const sec = c.get("security");
    if (!sec.principal.authenticated) {
      return c.json(
        { ok: false, status: "unauthorized", message: "Authentication required." },
        401,
      );
    }
    if (!isAdminPrincipal(sec.principal)) {
      return c.json({ ok: false, status: "forbidden", message: "Admin role required." }, 403);
    }
    return null;
  }

  // ---- Auth routes ----

  api.get("/auth/status", async (c) => {
    if (runtimeConfigHolder) {
      const cfg = await runtimeConfigHolder.get();
      return c.json({
        ok: true,
        allow_self_registration: cfg.allow_self_registration,
        oidc_configured: Boolean(cfg.oidc_issuer && cfg.oidc_audience),
        email_verification_enabled: Boolean(
          cfg.memit_email_token_secret &&
            cfg.jmap_session_url &&
            cfg.jmap_username &&
            cfg.jmap_password,
        ),
      });
    }
    return c.json({
      ok: true,
      allow_self_registration: allowSelfRegistration,
      oidc_configured: false,
      email_verification_enabled: Boolean(emailTokenSecret && mailer !== null),
    });
  });

  api.post("/auth/register", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const result = await registerLocalUser({
      storage,
      userStore,
      email: String(body.email ?? ""),
      password: String(body.password ?? ""),
      displayName: String(body.display_name ?? ""),
      bootstrapAdminEmails: cfg ? cfg.bootstrap_admin_emails : bootstrapAdminEmails,
      allowSelfRegistration: cfg ? cfg.allow_self_registration : allowSelfRegistration,
      minPasswordLength: cfg ? cfg.password_min_length : minPasswordLength,
      breachChecker,
      mailer: await effectiveMailer(),
      baseUrl: requestBaseUrl(c),
      tokenSecret: cfg ? cfg.memit_email_token_secret : emailTokenSecret,
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.post("/auth/login", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const result = await loginLocalUser(userStore, String(body.email ?? ""), String(body.password ?? ""));
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.post("/auth/password-reset/request", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const result = await requestPasswordReset({
      userStore,
      email: String(body.email ?? ""),
      mailer: await effectiveMailer(),
      baseUrl: requestBaseUrl(c),
      tokenSecret: cfg ? cfg.memit_email_token_secret : emailTokenSecret,
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.post("/auth/password-reset/confirm", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const result = await confirmPasswordReset({
      userStore,
      token: String(body.token ?? ""),
      newPassword: String(body.new_password ?? ""),
      tokenSecret: cfg ? cfg.memit_email_token_secret : emailTokenSecret,
      minPasswordLength: cfg ? cfg.password_min_length : minPasswordLength,
      breachChecker,
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.get("/auth/password-reset/form", (c) => {
    const token = c.req.query("token") ?? "";
    return c.html(buildPasswordResetFormHtml(token), 200, AUTH_HTML_HEADERS);
  });

  api.get("/auth/verify-email", async (c) => {
    const token = c.req.query("token") ?? "";
    if (!userStore) {
      return c.html(
        buildEmailVerifiedHtml(false, "User store is not configured on this instance."),
        503,
        AUTH_HTML_HEADERS,
      );
    }
    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const result = await verifyEmailAddress({
      userStore,
      token,
      tokenSecret: cfg ? cfg.memit_email_token_secret : emailTokenSecret,
    });
    return c.html(
      buildEmailVerifiedHtml(result.ok, result.message),
      result.httpStatus as 200,
      AUTH_HTML_HEADERS,
    );
  });

  // ---- Admin routes ----

  api.get("/admin/bootstrap-status", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    let cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    let userCount: number;
    try {
      userCount = await userStore.countUsers();
    } catch {
      if (runtimeConfigHolder) cfg = await runtimeConfigHolder.reload();
      userCount = await userStore.countUsers();
    }
    const effectiveBootstrap = cfg ? cfg.bootstrap_admin_emails : bootstrapAdminEmails;
    const bootstrapConfigured = effectiveBootstrap.length > 0;
    const sec = c.get("security");
    return c.json({
      ok: true,
      schema_ready: true,
      has_admin: userCount > 0,
      bootstrap_configured: bootstrapConfigured,
      setup_locked: userCount > 0 || !bootstrapConfigured,
      llm_configured: Boolean(cfg && cfg.llm_base_url && cfg.llm_model && cfg.llm_api_key),
      llm_api_key_source: cfg ? cfg.llm_api_key_source : "none",
      authenticated: sec.principal.authenticated,
      is_admin: isAdminPrincipal(sec.principal),
    });
  });

  api.post("/admin/setup/register", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const result = await setupInitialAdmin({
      storage,
      userStore,
      email: String(body.email ?? ""),
      password: String(body.password ?? ""),
      displayName: String(body.display_name ?? ""),
      minPasswordLength: cfg ? cfg.password_min_length : minPasswordLength,
      breachChecker,
      bootstrapAdminEmails: cfg ? cfg.bootstrap_admin_emails : bootstrapAdminEmails,
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.get("/admin/settings", async (c) => {
    const denied = requireAdmin(c);
    if (denied) return denied;
    if (!runtimeConfigHolder) {
      return c.json(
        { ok: false, status: "unavailable", message: "Site settings store unavailable." },
        503,
      );
    }
    const cfg = await runtimeConfigHolder.get();
    return c.json(serializeAdminSettings(cfg, requestBaseUrl(c)));
  });

  api.put("/admin/settings", async (c) => {
    const denied = requireAdmin(c);
    if (denied) return denied;
    if (!runtimeConfigHolder) {
      return c.json(
        { ok: false, status: "unavailable", message: "Site settings store unavailable." },
        503,
      );
    }
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const currentCfg = await runtimeConfigHolder.get();
    const updates: Record<string, string> = {};
    for (const urlKey of [
      "llm_base_url",
      "public_base_url",
      "jmap_session_url",
      "oidc_issuer",
      "oidc_jwks_url",
      "scorer_base_url",
    ]) {
      if (urlKey in body) {
        const cleanedUrl = String(body[urlKey] ?? "").trim().replace(/\/+$/, "");
        if (cleanedUrl && urlKey !== "public_base_url") {
          const urlErr = validateSafeServiceUrl(cleanedUrl, urlKey);
          if (urlErr) {
            return c.json({ ok: false, status: "validation_failed", message: urlErr }, 422);
          }
        }
        updates[urlKey] = cleanedUrl;
      }
    }
    for (const strKey of [
      "llm_model",
      "scorer_model",
      "email_allowed_senders",
      "jmap_username",
      "jmap_from_email",
      "oidc_audience",
      "oidc_algorithms",
      "oidc_actor_claim",
      "oidc_roles_claim",
      "oidc_provider_name",
    ]) {
      if (strKey in body) {
        updates[strKey] = String(body[strKey] ?? "").trim();
      }
    }
    for (const secretKey of [
      "llm_api_key",
      "memit_email_token_secret",
      "jmap_password",
      "scorer_api_key",
    ]) {
      if (secretKey in body) {
        const rawSecret = String(body[secretKey] ?? "").trim();
        if (rawSecret) updates[secretKey] = rawSecret;
      }
    }
    if (
      "scorer_base_url" in updates &&
      updates.scorer_base_url &&
      updates.scorer_base_url !== currentCfg.scorer_base_url.trim().replace(/\/+$/, "") &&
      currentCfg.scorer_api_key &&
      !updates.scorer_api_key
    ) {
      return c.json(
        {
          ok: false,
          status: "validation_failed",
          message: "Changing scorer_base_url requires re-entering scorer_api_key.",
        },
        400,
      );
    }
    if ("scorer_batch_size" in body) {
      const rawBatch = Number.parseInt(String(body.scorer_batch_size ?? "").trim(), 10);
      if (!Number.isFinite(rawBatch) || rawBatch < 1 || rawBatch > 50) {
        return c.json(
          {
            ok: false,
            status: "validation_failed",
            message: "scorer_batch_size must be an integer between 1 and 50.",
          },
          422,
        );
      }
      updates.scorer_batch_size = String(rawBatch);
    }
    if ("max_asset_size_mb" in body) {
      const rawStr = String(body.max_asset_size_mb ?? "").trim();
      const parsed = /^\d+$/.test(rawStr) ? Number(rawStr) : Number.NaN;
      if (
        !Number.isInteger(parsed) ||
        parsed < MIN_MAX_ASSET_SIZE_MB ||
        parsed > MAX_MAX_ASSET_SIZE_MB
      ) {
        return c.json(
          {
            ok: false,
            status: "validation_failed",
            message: `max_asset_size_mb must be an integer between ${MIN_MAX_ASSET_SIZE_MB} and ${MAX_MAX_ASSET_SIZE_MB}.`,
          },
          400,
        );
      }
      updates.max_asset_size_mb = String(parsed);
    }
    if ("mcp_max_asset_size_mb" in body) {
      const rawStr = String(body.mcp_max_asset_size_mb ?? "").trim();
      const parsed = /^\d+$/.test(rawStr) ? Number(rawStr) : Number.NaN;
      if (
        !Number.isInteger(parsed) ||
        parsed < MIN_MCP_MAX_ASSET_SIZE_MB ||
        parsed > MAX_MCP_MAX_ASSET_SIZE_MB
      ) {
        return c.json(
          {
            ok: false,
            status: "validation_failed",
            message: `mcp_max_asset_size_mb must be an integer between ${MIN_MCP_MAX_ASSET_SIZE_MB} and ${MAX_MCP_MAX_ASSET_SIZE_MB}.`,
          },
          400,
        );
      }
      updates.mcp_max_asset_size_mb = String(parsed);
    }
    if (
      "llm_base_url" in updates &&
      updates.llm_base_url &&
      updates.llm_base_url !== currentCfg.llm_base_url.trim().replace(/\/+$/, "") &&
      currentCfg.llm_api_key &&
      !updates.llm_api_key
    ) {
      return c.json(
        {
          ok: false,
          status: "validation_failed",
          message: "Changing llm_base_url requires re-entering llm_api_key.",
        },
        400,
      );
    }
    if (
      "jmap_session_url" in updates &&
      updates.jmap_session_url &&
      updates.jmap_session_url !== currentCfg.jmap_session_url.trim().replace(/\/+$/, "") &&
      currentCfg.jmap_password &&
      !updates.jmap_password
    ) {
      return c.json(
        {
          ok: false,
          status: "validation_failed",
          message: "Changing jmap_session_url requires re-entering jmap_password.",
        },
        400,
      );
    }
    for (const boolKey of ["allow_self_registration", "force_https_redirect"]) {
      if (boolKey in body) {
        updates[boolKey] = body[boolKey] ? "true" : "false";
      }
    }
    if ("password_min_length" in body) {
      const rawLen = String(body.password_min_length ?? "").trim();
      if (rawLen) {
        try {
          updates.password_min_length = String(resolveMinPasswordLength(rawLen));
        } catch (err) {
          return c.json(
            { ok: false, status: "validation_failed", message: String(err) },
            422,
          );
        }
      }
    }
    const cfg = await runtimeConfigHolder.update(updates, c.get("security").principal.actor_id ?? "admin");
    return c.json(serializeAdminSettings(cfg, requestBaseUrl(c)));
  });

  api.post("/admin/settings/test-llm", async (c) => {
    const denied = requireAdmin(c);
    if (denied) return denied;
    if (!llmTestPoster) {
      return c.json({ ok: false, message: "HTTP poster unavailable for LLM connection test." }, 503);
    }
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const requestedBaseUrl = String(body.llm_base_url ?? "").trim().replace(/\/+$/, "");
    const configuredBaseUrl = cfg ? cfg.llm_base_url.trim().replace(/\/+$/, "") : "";
    const baseUrl = requestedBaseUrl || configuredBaseUrl;
    const urlErr = validateSafeServiceUrl(baseUrl, "llm_base_url");
    if (urlErr) {
      return c.json({ ok: false, message: urlErr }, 400);
    }
    const providedApiKey = String(body.llm_api_key ?? "").trim();
    if (requestedBaseUrl && requestedBaseUrl !== configuredBaseUrl && !providedApiKey) {
      return c.json(
        { ok: false, message: "Testing a different llm_base_url requires providing llm_api_key explicitly." },
        400,
      );
    }
    const model = String(body.llm_model || (cfg ? cfg.llm_model : "")).trim();
    const apiKey = providedApiKey || (cfg ? cfg.llm_api_key : "");
    const [ok, message] = await testOpenAiConnection({ baseUrl, model, apiKey, poster: llmTestPoster, timeoutSeconds: 15.0 });
    return c.json({ ok, message }, ok ? 200 : 400);
  });

  api.post("/admin/settings/test-scorer", async (c) => {
    const denied = requireAdmin(c);
    if (denied) return denied;
    if (!llmTestPoster) {
      return c.json({ ok: false, message: "HTTP poster unavailable for scorer connection test." }, 503);
    }
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const requestedBaseUrl = String(body.scorer_base_url ?? "").trim().replace(/\/+$/, "");
    const configuredBaseUrl = cfg ? cfg.scorer_base_url.trim().replace(/\/+$/, "") : "";
    const baseUrl = requestedBaseUrl || configuredBaseUrl;
    const urlErr = validateSafeServiceUrl(baseUrl, "scorer_base_url");
    if (urlErr) {
      return c.json({ ok: false, message: urlErr }, 400);
    }
    const providedApiKey = String(body.scorer_api_key ?? "").trim();
    if (requestedBaseUrl && requestedBaseUrl !== configuredBaseUrl && !providedApiKey) {
      return c.json(
        {
          ok: false,
          message: "Testing a different scorer_base_url requires providing scorer_api_key explicitly.",
        },
        400,
      );
    }
    const model = String(body.scorer_model || (cfg ? cfg.scorer_model : "")).trim();
    const apiKey = providedApiKey || (cfg ? cfg.scorer_api_key : "");
    const [ok, message] = await testGeminiDecisionsConnection({
      baseUrl,
      model,
      apiKey,
      poster: llmTestPoster,
    });
    return c.json({ ok, message }, ok ? 200 : 400);
  });

  api.post("/admin/test-email", async (c) => {
    const sec = c.get("security");
    if (!isAdminPrincipal(sec.principal)) {
      return c.json({ ok: false, status: "forbidden", message: "Admin role is required." }, 403);
    }
    const activeMailer = await effectiveMailer();
    if (!activeMailer) {
      return c.json(
        {
          ok: false,
          status: "email_unavailable",
          message:
            "Outbound email is not configured: set JMAP_SESSION_URL, JMAP_USERNAME, and JMAP_PASSWORD.",
        },
        503,
      );
    }
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    let to: string;
    try {
      to = normalizeEmail(String(body.to ?? ""));
    } catch (err) {
      return c.json({ ok: false, status: "validation_failed", message: String(err) }, 422);
    }
    const subject = String(body.subject || "Memit test email");
    const textBody = String(body.body || "This is a test email from Memit.");
    try {
      await activeMailer.sendMail(to, subject, textBody);
    } catch (err) {
      const msg = err instanceof JmapMailError ? err.message : String(err);
      return c.json({ ok: false, status: "email_send_failed", message: msg }, 502);
    }
    return c.json({ ok: true, status: "sent", message: `Test email sent to '${to}'.` }, 200);
  });

  api.get("/admin/users", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const parsedLimit = Number.parseInt(c.req.query("limit") ?? "100", 10);
    const limit = Number.isFinite(parsedLimit) ? parsedLimit : 100;
    const sec = c.get("security");
    const result = await adminListUsers(userStore, sec.principal, limit);
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.post("/admin/users", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const rawRoles = body.roles;
    const roles = Array.isArray(rawRoles) ? rawRoles.map(String) : ["user"];
    const rawPw = body.password;
    const sec = c.get("security");
    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const result = await adminCreateUser({
      storage,
      userStore,
      principal: sec.principal,
      email: String(body.email ?? ""),
      displayName: String(body.display_name ?? ""),
      password: rawPw !== undefined && rawPw !== null ? String(rawPw) : null,
      roles,
      minPasswordLength: cfg ? cfg.password_min_length : minPasswordLength,
      breachChecker,
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.patch("/admin/users/:user_id", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const targetUserId = c.req.param("user_id");
    const rawRoles = body.roles;
    const roles = Array.isArray(rawRoles) ? rawRoles.map(String) : null;
    const sec = c.get("security");
    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const result = await adminUpdateUser({
      storage,
      userStore,
      principal: sec.principal,
      targetUserId,
      displayName: body.display_name !== undefined && body.display_name !== null ? String(body.display_name) : null,
      roles,
      status: body.status !== undefined && body.status !== null ? String(body.status) : null,
      password: body.password !== undefined && body.password !== null ? String(body.password) : null,
      minPasswordLength: cfg ? cfg.password_min_length : minPasswordLength,
      breachChecker,
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  // ---- Self-service user routes ----

  api.get("/users/me", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const sec = c.get("security");
    const result = await getMyProfile(userStore, sec.principal);
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.post("/users/me/password", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const sec = c.get("security");
    const currentPw = body.current_password;
    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const result = await setMyPassword({
      userStore,
      principal: sec.principal,
      newPassword: String(body.new_password ?? ""),
      currentPassword: currentPw !== undefined && currentPw !== null ? String(currentPw) : null,
      minPasswordLength: cfg ? cfg.password_min_length : minPasswordLength,
      breachChecker,
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.post("/users/me/tokens", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const rawDays = body.expires_in_days;
    if (rawDays !== undefined && rawDays !== null && (typeof rawDays !== "number" || !Number.isInteger(rawDays))) {
      return c.json(
        { ok: false, status: "validation_failed", message: "expires_in_days must be an integer or null." },
        422,
      );
    }
    const sec = c.get("security");
    const result = await createMyMcpToken({
      userStore,
      principal: sec.principal,
      name: String(body.name || "mcp-client"),
      expiresInDays: rawDays ?? null,
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.get("/users/me/tokens", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const includeRevoked = (c.req.query("include_revoked") ?? "false").toLowerCase() === "true";
    const sec = c.get("security");
    const result = await listMyTokens(userStore, sec.principal, includeRevoked);
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.delete("/users/me/tokens/:token_id", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const tokenId = c.req.param("token_id");
    const sec = c.get("security");
    const result = await revokeMyToken(userStore, sec.principal, tokenId);
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.post("/users/me/oauth-clients", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const sec = c.get("security");
    const result = await createMyOAuthClient({
      userStore,
      principal: sec.principal,
      clientName: String(body.client_name || "Cloud MCP"),
      redirectUrisText: String(body.redirect_uris_text ?? ""),
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.get("/users/me/oauth-clients", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const includeRevoked = (c.req.query("include_revoked") ?? "false").toLowerCase() === "true";
    const sec = c.get("security");
    const result = await listMyOAuthClients(userStore, sec.principal, includeRevoked);
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.delete("/users/me/oauth-clients/:client_id", async (c) => {
    if (!userStore) return noUserStoreResp(c);
    const clientId = c.req.param("client_id");
    const sec = c.get("security");
    const result = await revokeMyOAuthClient(userStore, sec.principal, clientId);
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  // ---- Wiki page routes ----

  api.post("/pages/submit", async (c) => {
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    if (!body.page || typeof body.page !== "object" || Array.isArray(body.page)) {
      return c.json(
        {
          ok: false,
          status: "validation_failed",
          message: "Request body must be a JSON object with a 'page' object.",
        },
        400,
      );
    }
    const rawBase = body.base_revision;
    let baseRevision: number | null;
    if (rawBase === undefined || rawBase === null) {
      baseRevision = null;
    } else if (typeof rawBase === "number" && Number.isInteger(rawBase)) {
      baseRevision = rawBase;
    } else {
      return c.json(
        { ok: false, status: "validation_failed", message: "base_revision must be an integer or null." },
        400,
      );
    }

    const rawRestricted = body.read_restricted;
    let requestedRestricted: boolean | null;
    if (rawRestricted === undefined || rawRestricted === null) {
      requestedRestricted = null;
    } else if (typeof rawRestricted === "boolean") {
      requestedRestricted = rawRestricted;
    } else {
      return c.json(
        { ok: false, status: "validation_failed", message: "read_restricted must be a boolean or null." },
        400,
      );
    }

    const rawConfirm = body.confirm_new_page ?? false;
    if (typeof rawConfirm !== "boolean") {
      return c.json(
        { ok: false, status: "validation_failed", message: "confirm_new_page must be a boolean." },
        400,
      );
    }

    const sec = c.get("security");
    const result = await submitWikiVersion({
      storage,
      reviewer,
      principal: sec.principal,
      sourceIp: sec.sourceIp,
      page: body.page as Record<string, unknown>,
      baseRevision,
      requestedReadRestricted: requestedRestricted,
      vectorIndex,
      queryStore,
      confirmNewPage: rawConfirm,
    });
    return c.json(submissionResultToDict(result), result.httpStatus as 200);
  });

  api.get("/pages/:page_id", async (c) => {
    const pageId = c.req.param("page_id");
    const revParam = c.req.query("revision");
    let revision: number | null = null;
    if (revParam !== undefined) {
      if (!/^-?\d+$/.test(revParam)) {
        return c.json({ ok: false, status: "validation_failed", message: "revision must be int" }, 400);
      }
      revision = Number.parseInt(revParam, 10);
    }
    const rawFields = c.req.query("fields");
    const fields = rawFields
      ? rawFields.split(",").map((f) => f.trim()).filter(Boolean)
      : null;
    const sec = c.get("security");
    const result = await readWikiPage({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId, revision, fields });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.get("/pages/:page_id/revisions", async (c) => {
    const pageId = c.req.param("page_id");
    const sec = c.get("security");
    const result = await listWikiRevisions({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.get("/pages/:page_id/diff", async (c) => {
    const pageId = c.req.param("page_id");
    const rawFrom = c.req.query("from");
    const rawTo = c.req.query("to");
    if (!rawFrom || !rawTo || !/^-?\d+$/.test(rawFrom) || !/^-?\d+$/.test(rawTo)) {
      return c.json(
        {
          ok: false,
          status: "validation_failed",
          message: "Integer query parameters 'from' and 'to' are required.",
        },
        400,
      );
    }
    const sec = c.get("security");
    const result = await diffWikiRevisions({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId, fromRevision: Number.parseInt(rawFrom, 10), toRevision: Number.parseInt(rawTo, 10) });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.get("/pages/:page_id/impact", async (c) => {
    const pageId = c.req.param("page_id");
    const sec = c.get("security");
    const impact = await analyzePageImpact({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, pageId });
    if (!impact) {
      return c.json({ ok: false, status: "not_found", message: `Page '${pageId}' not found.` }, 404);
    }
    return c.json(impact, 200);
  });

  api.post("/pages/:page_id/lock", async (c) => {
    const pageId = c.req.param("page_id");
    const sec = c.get("security");
    const result = await lockWikiPage({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.post("/pages/:page_id/unlock", async (c) => {
    const pageId = c.req.param("page_id");
    const sec = c.get("security");
    const result = await unlockWikiPage({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.delete("/pages/:page_id", async (c) => {
    const pageId = c.req.param("page_id");
    const sec = c.get("security");
    const result = await deleteWikiPage({ storage, principal: sec.principal, sourceIp: sec.sourceIp, pageId, vectorIndex });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  // ---- Email ingestion & original asset retrieval ----

  api.post("/emails/ingest", async (c) => {
    const sec = c.get("security");
    if (!sec.principal.authenticated) {
      return c.json(
        { ok: false, status: "unauthenticated", message: "Authentication required." },
        401,
      );
    }
    if (!isEmailVerifiedPrincipal(sec.principal)) {
      return c.json(
        {
          ok: false,
          status: "forbidden",
          message: unverifiedEmailMessage(sec.principal, "writing"),
        },
        403,
      );
    }
    const rules = await storage.listAccessRules();
    const decision = evaluateAccess(
      rules,
      sec.principal,
      Action.WRITE,
      PENDING_QUEUE_RESOURCE,
      sec.sourceIp,
    );
    if (!decision.allowed) {
      return c.json({ ok: false, status: "forbidden", message: `Forbidden: ${decision.reason}` }, 403);
    }

    const rawEml = await readBoundedBody(c, MAX_RAW_EMAIL_BYTES);
    if (rawEml instanceof Response) return rawEml;
    if (rawEml.byteLength === 0) {
      return c.json(
        { ok: false, status: "validation_failed", message: "Empty raw email payload." },
        400,
      );
    }
    const envelopeFrom = c.req.header("x-envelope-from") ?? "";
    const envelopeTo = c.req.header("x-envelope-to") ?? "";
    const effectiveSenders = runtimeConfigHolder
      ? (await runtimeConfigHolder.get()).email_allowed_senders
      : allowedEmailSenders;
    try {
      const record = await ingestRawEmail({
        emailStore,
        blobs,
        rawEml,
        envelopeFrom,
        envelopeTo,
        allowedSenders: effectiveSenders,
      });
      return c.json(
        {
          ok: true,
          status: record.status,
          email_id: record.email_id,
          message_id: record.message_id,
          raw_asset_id: record.raw_asset_id,
          attachments: [...record.attachments],
        },
        201,
      );
    } catch (err) {
      return c.json({ ok: false, status: "forbidden", message: String(err) }, 403);
    }
  });

  api.post("/assets", async (c) => {
    const sec = c.get("security");
    if (!sec.principal.authenticated || !sec.principal.actor_id) {
      return c.json(
        { ok: false, status: "unauthenticated", message: "Authentication required." },
        401,
      );
    }
    if (!isEmailVerifiedPrincipal(sec.principal)) {
      return c.json(
        {
          ok: false,
          status: "forbidden",
          message: unverifiedEmailMessage(sec.principal, "uploading attachments"),
        },
        403,
      );
    }

    const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
    const limits = resolveUploadLimits(cfg);
    const contentType = (c.req.header("content-type") ?? "").trim();
    const isMultipart = contentType.toLowerCase().startsWith("multipart/form-data");

    const rawCl = (c.req.header("content-length") ?? "").trim();
    if (rawCl) {
      const parsedCl = Number.parseInt(rawCl, 10);
      const headerCeiling = isMultipart
        ? limits.max_asset_size_bytes + 256 * 1024
        : limits.max_asset_size_bytes;
      if (Number.isFinite(parsedCl) && parsedCl > headerCeiling) {
        const tooLarge = buildFileTooLargeResult(parsedCl, limits);
        return c.json(operationResultToDict(tooLarge), 413);
      }
    }

    let data: Uint8Array;
    let filename: string | null = null;
    let mediaType: string | null = null;

    if (isMultipart) {
      let form: FormData;
      try {
        form = await c.req.raw.formData();
      } catch (err) {
        return c.json(
          {
            ok: false,
            status: "validation_failed",
            message: `Invalid multipart/form-data payload: ${String(err)}`,
          },
          400,
        );
      }
      const fileEntry = form.get("file");
      if (!fileEntry || typeof fileEntry === "string") {
        return c.json(
          {
            ok: false,
            status: "validation_failed",
            message: "Multipart upload requires a 'file' form field.",
          },
          400,
        );
      }
      const file = fileEntry as File;
      if (file.size > limits.max_asset_size_bytes) {
        const tooLarge = buildFileTooLargeResult(file.size, limits);
        return c.json(operationResultToDict(tooLarge), 413);
      }
      data = new Uint8Array(await file.arrayBuffer());
      const formFilename = form.get("filename");
      const formMediaType = form.get("media_type");
      filename =
        (typeof formFilename === "string" && formFilename.trim()) ||
        file.name ||
        c.req.header("x-filename") ||
        c.req.query("filename") ||
        null;
      mediaType =
        (typeof formMediaType === "string" && formMediaType.trim()) ||
        file.type ||
        null;
    } else {
      const stream = c.req.raw.body;
      if (!stream) {
        data = new Uint8Array(0);
      } else {
        const reader = stream.getReader();
        const chunks: Uint8Array[] = [];
        let total = 0;
        const cap = limits.max_asset_size_bytes + 1;
        try {
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            if (value) {
              total += value.byteLength;
              if (total > limits.max_asset_size_bytes) {
                await reader.cancel().catch(() => {});
                const tooLarge = buildFileTooLargeResult(total, limits);
                return c.json(operationResultToDict(tooLarge), 413);
              }
              chunks.push(value);
              if (total >= cap) break;
            }
          }
        } finally {
          reader.releaseLock();
        }
        data = new Uint8Array(total);
        let offset = 0;
        for (const chunk of chunks) {
          data.set(chunk, offset);
          offset += chunk.byteLength;
        }
      }
      filename = c.req.header("x-filename") ?? c.req.query("filename") ?? null;
      mediaType = contentType || null;
    }

    const result = await uploadDirectAssetAuthorized({
      emailStore,
      blobs,
      principal: sec.principal,
      data,
      filename,
      mediaType,
      limits,
      channel: "http",
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  api.get("/assets/:asset_id", async (c) => {
    const assetId = c.req.param("asset_id");
    const citingPageId = c.req.query("page_id") ?? null;
    const locator = c.req.query("locator") ?? null;
    const extractPage = (c.req.query("extract_page") ?? "false").trim().toLowerCase() === "true";
    const rawMode = (c.req.query("raw") ?? "false").trim().toLowerCase() === "true";
    const sec = c.get("security");

    if (rawMode && !extractPage) {
      const loaded = await retrieveOriginalAssetBytesAuthorized({
        storage,
        emailStore,
        blobs,
        principal: sec.principal,
        sourceIp: sec.sourceIp,
        assetId,
        citingPageId,
      });
      if (!loaded.ok) {
        return c.json(operationResultToDict(loaded.error), loaded.error.httpStatus as 200);
      }
      const safeName = sanitizeFilename(loaded.asset.filename, loaded.asset.media_type);
      return new Response(loaded.data as unknown as BodyInit, {
        status: 200,
        headers: {
          "Content-Type": loaded.asset.media_type,
          "Content-Disposition": `attachment; filename="${safeName}"`,
          "X-Content-Type-Options": "nosniff",
          "Content-Security-Policy": "sandbox",
          "Cache-Control": "private, max-age=300",
        },
      });
    }

    const result = await retrieveOriginalAssetAuthorized({
      storage,
      emailStore,
      blobs,
      principal: sec.principal,
      sourceIp: sec.sourceIp,
      assetId,
      citingPageId,
      locator,
      extractPage,
    });
    return c.json(operationResultToDict(result), result.httpStatus as 200);
  });

  // ---- Search, tags, sources, graph ----

  api.get("/search", async (c) => {
    const query = c.req.query("q") ?? "";
    const parsedLimit = Number.parseInt(c.req.query("limit") ?? "10", 10);
    const limit = Number.isFinite(parsedLimit) ? parsedLimit : 10;
    const sec = c.get("security");
    const data = await searchWikiPages({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, query, limit, vectorIndex });
    return c.json(data, 200);
  });

  api.post("/search/similar", async (c) => {
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    const rawLimit = body.limit ?? 10;
    const limit = typeof rawLimit === "number" ? Math.trunc(rawLimit) : Number.parseInt(String(rawLimit), 10);
    if (!Number.isFinite(limit)) {
      return c.json({ ok: false, status: "validation_failed", message: "limit must be an integer." }, 422);
    }
    const sec = c.get("security");
    const data = await findSimilarWikiPages({
      storage,
      queryStore,
      principal: sec.principal,
      sourceIp: sec.sourceIp,
      title: String(body.title ?? ""),
      symptoms: Array.isArray(body.symptoms) ? body.symptoms.map(String) : [],
      searchPhrases: Array.isArray(body.search_phrases) ? body.search_phrases.map(String) : [],
      tags: Array.isArray(body.tags) ? body.tags.map(String) : [],
      limit,
      vectorIndex,
    });
    return c.json(data, 200);
  });

  api.get("/tags", async (c) => {
    const prefix = c.req.query("prefix") ?? null;
    const parsedLimit = Number.parseInt(c.req.query("limit") ?? "100", 10);
    const limit = Number.isFinite(parsedLimit) ? parsedLimit : 100;
    const sec = c.get("security");
    const data = await listWikiTags({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, prefix, limit });
    return c.json(data, 200);
  });

  api.get("/tags/pages", async (c) => {
    const rawTags = c.req.query("tags") ?? "";
    const tags = rawTags.split(",").map((t) => t.trim()).filter(Boolean);
    const rawMatch = (c.req.query("match") ?? "all").trim().toLowerCase();
    const matchMode = rawMatch === "any" ? "any" : "all";
    const parsedLimit = Number.parseInt(c.req.query("limit") ?? "50", 10);
    const limit = Number.isFinite(parsedLimit) ? parsedLimit : 50;
    const sec = c.get("security");
    const data = await findPagesByTags({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, tags, matchMode, limit });
    return c.json(data, 200);
  });

  api.get("/sources/pages", async (c) => {
    const sourceRef = c.req.query("ref") ?? "";
    const locatorPrefix = c.req.query("locator") ?? null;
    const parsedLimit = Number.parseInt(c.req.query("limit") ?? "50", 10);
    const limit = Number.isFinite(parsedLimit) ? parsedLimit : 50;
    const sec = c.get("security");
    const data = await findPagesBySource({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, sourceRef, locatorPrefix, limit });
    return c.json(data, 200);
  });

  api.get("/graph", async (c) => {
    const rootPageId = c.req.query("page_id") ?? null;
    const parsedDepth = Number.parseInt(c.req.query("depth") ?? "2", 10);
    const depth = Number.isFinite(parsedDepth) ? parsedDepth : 2;
    const includeTagLinks = (c.req.query("include_tag_links") ?? "true").trim().toLowerCase() !== "false";
    const sec = c.get("security");
    const data = await queryWikiGraph({ storage, queryStore, principal: sec.principal, sourceIp: sec.sourceIp, rootPageId, depth, includeTagLinks });
    return c.json(data, 200);
  });

  // ---- Maintenance routes ----

  api.get("/maintenance/health", async (c) => {
    const asOf = c.req.query("as_of_date") ?? null;
    const sec = c.get("security");
    const data = await inspectWikiHealth({
      storage,
      queryStore,
      principal: sec.principal,
      sourceIp: sec.sourceIp,
      asOfDate: asOf,
      vectorIndex,
      repairVectors: isAdminPrincipal(sec.principal),
    });
    return c.json(data, 200);
  });

  api.post("/maintenance/backfill-vectors", async (c) => {
    const parsedLimit = Number.parseInt(c.req.query("limit") ?? "100", 10);
    const limit = Number.isFinite(parsedLimit) ? parsedLimit : 100;
    const sec = c.get("security");
    if (!vectorIndex) {
      return c.json(
        {
          ok: false,
          status: "vector_index_unavailable",
          message: "No vector index is configured on this deployment.",
        },
        503,
      );
    }
    const data = await backfillVectorIndex({ queryStore, vectorIndex, principal: sec.principal, limit });
    const status = data.ok ? 200 : data.status === "unauthenticated" ? 401 : 403;
    return c.json(data, status as 200);
  });

  api.post("/maintenance/update", async (c) => {
    const body = await readJsonDict(c);
    if (body instanceof Response) return body;
    if (!body.page || typeof body.page !== "object" || Array.isArray(body.page)) {
      return c.json({ ok: false, status: "validation_failed", message: "Missing 'page' object." }, 400);
    }
    if (typeof body.base_revision !== "number" || !Number.isInteger(body.base_revision)) {
      return c.json(
        { ok: false, status: "validation_failed", message: "Integer 'base_revision' is required." },
        400,
      );
    }
    const sec = c.get("security");
    const result = await runMaintenanceUpdate({
      storage,
      reviewer,
      principal: sec.principal,
      sourceIp: sec.sourceIp,
      page: body.page as Record<string, unknown>,
      baseRevision: body.base_revision,
      metadataOnly: Boolean(body.metadata_only ?? false),
      vectorIndex,
    });
    return c.json(submissionResultToDict(result), result.httpStatus as 200);
  });

  api.get("/maintenance/runs", async (c) => {
    const sec = c.get("security");
    if (!sec.principal.authenticated) {
      return c.json(
        { ok: false, status: "unauthenticated", message: "Authentication required." },
        401,
      );
    }
    if (!isAdminPrincipal(sec.principal)) {
      return c.json(
        { ok: false, status: "forbidden", message: "Admin privileges required." },
        403,
      );
    }
    const parsedLimit = Number.parseInt(c.req.query("limit") ?? "10", 10);
    const limit = Number.isFinite(parsedLimit) ? parsedLimit : 10;
    const runs = await queryStore.listMaintenanceRuns(limit);
    return c.json(
      {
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
      },
      200,
    );
  });

  return api;
}
