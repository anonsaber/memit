/**
 * Cloudflare TypeScript Worker entrypoint for Memit Wiki
 * (HTTP, MCP, Internal API, OAuth 2.1, Email Routing, and Cron).
 */

import { Hono, type Context } from "hono";
import {
  ANONYMOUS_PRINCIPAL,
  AuthenticationError,
  ChainIdentityAdapter,
  FetchJsonGetter,
  type IdentityAdapter,
  OidcJwksIdentityAdapter,
  parseBearerToken,
  type Principal,
  type RequestAuthContext,
  type SecurityState,
  StaticTokenIdentityAdapter,
} from "./wiki/auth/identity.js";
import { extractTrustedClientIp } from "./wiki/auth/identity.js";
import { LocalTokenIdentityAdapter, OidcEmailBindingIdentityAdapter, utcNowIso } from "./wiki/auth/users.js";
import {
  DEFAULT_MIN_PASSWORD_LENGTH,
  resolveMinPasswordLength,
} from "./wiki/auth/users.js";
import { type BlobStore, MemoryBlobStore, R2BlobStore } from "./wiki/blobs.js";
import { cleanupOrphanAssets } from "./wiki/assets.js";
import { ensureD1Migrations } from "./wiki/storage/migrations.js";
import {
  getAppleTouchIconPngBytes,
  getFaviconIcoBytes,
  getIconPngBytes,
} from "./wiki/brand-assets.js";
import { BUILD_INFO } from "./wiki/build-info.js";
import { API_VERSION, FIELD_COUNT, SCHEMA_VERSION, validatePage } from "./wiki/contract.js";
import { buildAdminHtml } from "./wiki/admin-page.js";
import { buildDashHtml } from "./wiki/dash-page.js";
import {
  EmailIngestionRejectedError,
  ingestRawEmail,
  isSenderAllowed,
  MAX_RAW_EMAIL_BYTES,
} from "./wiki/email-ingest.js";
import { buildHealthHtml } from "./wiki/health-page.js";
import {
  DEFAULT_SCORER_MODEL,
  DynamicGeminiDecisionsScorer,
  type PageScorer,
  runScheduledPageScoringBatch,
} from "./wiki/scorer.js";
import {
  type AppVariables,
  buildInternalApiApp,
} from "./wiki/internal-api.js";
import {
  FetchJmapTransport,
  type JmapMailSender,
  type JmapTransport,
} from "./wiki/jmap-mail.js";
import { buildLandingHtml } from "./wiki/landing-page.js";
import { runAndRecordHealthScan } from "./wiki/maintenance.js";
import { createWikiMcpHttpHandler } from "./wiki/mcp-tools.js";
import { buildOAuthAuthorizeHtml, buildOAuthErrorHtml } from "./wiki/oauth-pages.js";
import {
  authorizeWithCredentials,
  exchangeAuthorizationCode,
  registerDynamicOAuthClient,
  validateAuthorizeRequest,
} from "./wiki/oauth-service.js";
import { langCookieHeader, resolveUiLang, type UiLang, brandIconSvg } from "./wiki/page-style.js";
import { FetchTextGetter, PasswordBreachChecker } from "./wiki/password-breach.js";
import {
  type ContentReviewer,
  DynamicOpenAiContentReviewer,
  FetchJsonPoster,
  type HttpJsonPoster,
} from "./wiki/review.js";
import {
  buildLlmsFullTxt,
  buildLlmsTxt,
  buildRobotsTxt,
  buildSitemapXml,
  getOgImageBytes,
  resolvePublicOrigin,
} from "./wiki/seo-geo.js";
import { SKILL_FILES } from "./wiki/skill-package.js";
import { buildSkillZipBytes } from "./wiki/skill-zip.js";
import {
  D1SettingsStore,
  D1UserStore,
  type EnvConfigDefaults,
  resolveMaxAssetSizeMb,
  resolveMcpMaxAssetSizeMb,
  RuntimeConfigHolder,
} from "./wiki/storage/d1-user-settings-store.js";
import {
  D1EmailAssetStore,
  D1QueryStore,
  D1WikiStorage,
} from "./wiki/storage/d1-wiki-store.js";
import type {
  EmailAssetStore,
  QueryStore,
  UserStore,
  WikiStorage,
} from "./wiki/storage/types.js";
import { ensureBootstrapAdminRule } from "./wiki/user-service.js";
import {
  CloudflareVectorIndex,
  NullVectorIndex,
  type VectorIndex,
  WorkersAiEmbeddingProvider,
} from "./wiki/vector-index.js";

export interface WorkerEnv {
  WIKI_DB: D1Database;
  WIKI_BLOBS?: R2Bucket;
  AI?: Ai;
  VECTORIZE?: VectorizeIndex;
  BOOTSTRAP_ADMIN_EMAILS?: string;
  AUTH_TOKENS_JSON?: string;
  LLM_BASE_URL?: string;
  LLM_MODEL?: string;
  LLM_API_KEY?: string;
  ALLOW_SELF_REGISTRATION?: string;
  FORCE_HTTPS_REDIRECT?: string;
  PASSWORD_MIN_LENGTH?: string;
  EMAIL_ALLOWED_SENDERS?: string;
  MEMIT_EMAIL_TOKEN_SECRET?: string;
  PUBLIC_BASE_URL?: string;
  JMAP_SESSION_URL?: string;
  JMAP_USERNAME?: string;
  JMAP_PASSWORD?: string;
  JMAP_FROM_EMAIL?: string;
  OIDC_ISSUER?: string;
  OIDC_AUDIENCE?: string;
  OIDC_JWKS_URL?: string;
  OIDC_ALGORITHMS?: string;
  OIDC_ACTOR_CLAIM?: string;
  OIDC_ROLES_CLAIM?: string;
  OIDC_PROVIDER_NAME?: string;
  SCORER_BASE_URL?: string;
  SCORER_MODEL?: string;
  SCORER_API_KEY?: string;
  SCORER_BATCH_SIZE?: string;
  MAX_ASSET_SIZE_MB?: string;
  MCP_MAX_ASSET_SIZE_MB?: string;
}

const CLOUDFLARE_TRUSTED_IP_HEADERS: readonly string[] = ["CF-Connecting-IP"];
const RUNTIME_NAME = "cloudflare-typescript-worker";

const LANDING_HTML_HEADERS: Record<string, string> = {
  "X-Frame-Options": "DENY",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
};

const PROBE_ERROR_COUNT = validatePage({}).length;
const PROBE_EXPECTED_ERROR_COUNT = FIELD_COUNT;

const jwksAdapterCache = new Map<string, OidcJwksIdentityAdapter>();

function isSafeHostHeader(host: string): boolean {
  if (!host || host.length > 255) return false;
  return /^(?:[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*|\[[0-9A-Fa-f:]+\])(?::[0-9]{1,5})?$/.test(host);
}

function readEnvStr(env: WorkerEnv | undefined, key: keyof WorkerEnv): string {
  if (!env) return "";
  const val = env[key];
  return typeof val === "string" ? val.trim() : "";
}

function readBootstrapAdminEmails(env: WorkerEnv | undefined): string[] {
  const raw = readEnvStr(env, "BOOTSTRAP_ADMIN_EMAILS");
  if (!raw) return [];
  return raw
    .split(",")
    .map((item) => item.trim().toLowerCase())
    .filter(Boolean);
}

function readBoolEnv(env: WorkerEnv | undefined, key: keyof WorkerEnv, defaultVal: boolean): boolean {
  const raw = readEnvStr(env, key).toLowerCase();
  if (!raw) return defaultVal;
  return !["false", "0", "no", "off"].includes(raw);
}

function parseStaticTokens(rawTokens: string): Map<string, Principal> {
  const tokenMap = new Map<string, Principal>();
  if (!rawTokens) return tokenMap;
  try {
    const parsed = JSON.parse(rawTokens) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return tokenMap;
    for (const [token, spec] of Object.entries(parsed as Record<string, unknown>)) {
      if (!token || !spec || typeof spec !== "object" || Array.isArray(spec)) continue;
      const obj = spec as Record<string, unknown>;
      if (!obj.actor_id) continue;
      tokenMap.set(token, {
        actor_id: String(obj.actor_id),
        authenticated: true,
        roles: new Set(Array.isArray(obj.roles) ? obj.roles.map(String) : []),
        provider: String(obj.provider || "static"),
        claims:
          obj.claims && typeof obj.claims === "object" && !Array.isArray(obj.claims)
            ? (obj.claims as Record<string, unknown>)
            : {},
      });
    }
  } catch {
    console.error("Ignoring malformed AUTH_TOKENS_JSON.");
  }
  return tokenMap;
}

class DynamicOidcIdentityAdapter implements IdentityAdapter {
  constructor(
    private readonly runtimeConfig: RuntimeConfigHolder,
    private readonly userStore: UserStore,
    private readonly storage: WikiStorage,
  ) {}

  async authenticate(context: RequestAuthContext): Promise<Principal | null> {
    // [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred.
    // Short-circuit before loading runtime config from D1 when no Bearer token is present.
    if (!parseBearerToken(context.authorization_header)) return null;
    const cfg = await this.runtimeConfig.get();
    if (!cfg.oidc_issuer || !cfg.oidc_audience) return null;
    const jwksUrl = cfg.oidc_jwks_url || null;
    const cacheKey = JSON.stringify([
      cfg.oidc_issuer,
      cfg.oidc_audience,
      jwksUrl,
      cfg.oidc_algorithms,
      cfg.oidc_actor_claim,
      cfg.oidc_roles_claim,
      cfg.oidc_provider_name,
    ]);
    let oidcAdapter = jwksAdapterCache.get(cacheKey);
    if (!oidcAdapter) {
      oidcAdapter = new OidcJwksIdentityAdapter({
        issuer: cfg.oidc_issuer,
        audience: cfg.oidc_audience,
        jwksUrl,
        getter: new FetchJsonGetter(),
        algorithms: cfg.oidc_algorithms,
        actorClaim: cfg.oidc_actor_claim,
        rolesClaim: cfg.oidc_roles_claim,
        providerName: cfg.oidc_provider_name,
        cacheTtlSeconds: 300,
        timeoutSeconds: 10,
      });
      jwksAdapterCache.set(cacheKey, oidcAdapter);
    }
    const bound = new OidcEmailBindingIdentityAdapter({
      oidcAdapter,
      userStore: this.userStore,
      bootstrapAdminEmails: cfg.bootstrap_admin_emails,
      onAdminProvisioned: (ts: string) => ensureBootstrapAdminRule(this.storage, ts),
      allowSelfRegistration: cfg.allow_self_registration,
    });
    return bound.authenticate(context);
  }
}

export interface BuildAppOptions {
  identityAdapter: ChainIdentityAdapter;
  storage: WikiStorage;
  emailStore: EmailAssetStore;
  queryStore: QueryStore;
  blobs: BlobStore;
  reviewer: ContentReviewer;
  trustedIpHeaders?: readonly string[];
  vectorIndex?: VectorIndex | null;
  userStore?: UserStore | null;
  bootstrapAdminEmails?: readonly string[];
  allowSelfRegistration?: boolean;
  forceHttpsRedirect?: boolean;
  minPasswordLength?: number;
  breachChecker?: PasswordBreachChecker | null;
  mailer?: JmapMailSender | null;
  emailTokenSecret?: string;
  publicBaseUrl?: string;
  allowedEmailSenders?: readonly string[];
  runtimeConfigHolder?: RuntimeConfigHolder | null;
  llmTestPoster?: HttpJsonPoster | null;
  jmapTransport?: JmapTransport | null;
  scorer?: PageScorer | null;
  db?: D1Database | null;
}

export function buildApp(options: BuildAppOptions): Hono<{ Variables: AppVariables }> {
  const app = new Hono<{ Variables: AppVariables }>();
  const {
    identityAdapter,
    storage,
    emailStore,
    queryStore,
    blobs,
    reviewer,
    trustedIpHeaders = CLOUDFLARE_TRUSTED_IP_HEADERS,
    vectorIndex = new NullVectorIndex(),
    userStore = null,
    bootstrapAdminEmails = [],
    allowSelfRegistration = true,
    forceHttpsRedirect = false,
    minPasswordLength = DEFAULT_MIN_PASSWORD_LENGTH,
    breachChecker = null,
    mailer = null,
    emailTokenSecret = "",
    publicBaseUrl = "",
    allowedEmailSenders = [],
    runtimeConfigHolder = null,
    llmTestPoster = null,
    jmapTransport = null,
    scorer = null,
    db = null,
  } = options;

  const cleanPublicBase = publicBaseUrl.trim().replace(/\/+$/, "");

  // 1. API version headers & RFC 9728 401 WWW-Authenticate header
  app.use("*", async (c, next) => {
    await next();
    c.res.headers.set("X-Memit-API-Version", API_VERSION);
    c.res.headers.set("X-Memit-Schema-Version", String(SCHEMA_VERSION));
    if (c.res.status === 401 && !c.res.headers.has("WWW-Authenticate")) {
      const origin = await resolveOAuthOrigin(c);
      const metaUrl = origin
        ? `${origin}/.well-known/oauth-protected-resource`
        : "/.well-known/oauth-protected-resource";
      c.res.headers.set("WWW-Authenticate", `Bearer resource_metadata="${metaUrl}"`);
    }
  });

  // 2. Optional HTTPS redirect middleware (short-circuit before loading runtime config on HTTPS/localhost)
  app.use("*", async (c, next) => {
    const url = new URL(c.req.url);
    const forwardedProto = (c.req.header("x-forwarded-proto") ?? "")
      .split(",")[0]
      ?.trim()
      .toLowerCase();
    const scheme = forwardedProto || url.protocol.replace(":", "").toLowerCase();
    const host = (c.req.header("host") ?? "").trim();
    const hostname = host.replace(/:[0-9]{1,5}$/, "").toLowerCase();
    const isLocalhost = hostname === "localhost" || hostname === "127.0.0.1" || hostname === "[::1]";
    if (scheme === "http" && !isLocalhost) {
      let shouldRedirect = forceHttpsRedirect;
      let effectiveBase = cleanPublicBase;
      if (runtimeConfigHolder) {
        const cfg = await runtimeConfigHolder.get();
        shouldRedirect = cfg.force_https_redirect;
        effectiveBase = cfg.public_base_url || cleanPublicBase;
      }
      if (shouldRedirect && (effectiveBase || isSafeHostHeader(host))) {
        const base = effectiveBase || `https://${host}`;
        const location = `${base}${url.pathname}${url.search}`;
        return new Response(null, { status: 308, headers: { Location: location } });
      }
    }
    await next();
  });

  // 3. Authentication middleware
  app.use("*", async (c, next) => {
    const rawHeaders: Record<string, string> = {};
    c.req.raw.headers.forEach((v, k) => {
      rawHeaders[k.toLowerCase()] = v;
    });
    const sourceIp = extractTrustedClientIp(rawHeaders, trustedIpHeaders, null);
    const authHeader = rawHeaders.authorization ?? "";
    let bearerToken: string | null = null;
    if (authHeader.toLowerCase().startsWith("bearer ")) {
      const token = authHeader.slice(7).trim();
      if (token) bearerToken = token;
    }
    const authCtx: RequestAuthContext = {
      authorization_header: authHeader,
      source_ip: sourceIp,
      headers: rawHeaders,
    };
    let principal: Principal = ANONYMOUS_PRINCIPAL;
    try {
      principal = await identityAdapter.authenticate(authCtx);
    } catch (err) {
      if (err instanceof AuthenticationError) {
        return c.json({ error: "invalid_token", detail: (err instanceof Error ? err.message : String(err)) }, 401);
      }
      throw err;
    }
    c.set("security", { principal, sourceIp });
    await next();
  });

  function resolveLang(c: Context<{ Variables: AppVariables }>): UiLang {
    return resolveUiLang(
      c.req.query("lang") ?? "",
      c.req.header("cookie") ?? "",
      c.req.header("accept-language") ?? "",
    );
  }

  function uiHeaders(c: Context<{ Variables: AppVariables }>, lang: UiLang): Record<string, string> {
    const headers: Record<string, string> = { ...LANDING_HTML_HEADERS };
    const qLang = (c.req.query("lang") ?? "").trim().toLowerCase();
    if (qLang === "en" || qLang === "zh") {
      const url = new URL(c.req.url);
      headers["Set-Cookie"] = langCookieHeader(lang, url.protocol === "https:");
    }
    return headers;
  }

  async function resolveOAuthOrigin(c: Context<{ Variables: AppVariables }>): Promise<string> {
    if (runtimeConfigHolder) {
      const cfgBase = (await runtimeConfigHolder.get()).public_base_url.trim().replace(/\/+$/, "");
      if (cfgBase) return cfgBase;
    }
    if (cleanPublicBase) return cleanPublicBase;
    const url = new URL(c.req.url);
    return `${url.protocol}//${url.host}`;
  }

  // ---- Root & Health ----

  app.get("/", async (c) => {
    const accept = (c.req.header("accept") ?? "").toLowerCase();
    if (accept.includes("text/html")) {
      const lang = resolveUiLang(
        "",
        c.req.header("cookie") ?? "",
        c.req.header("accept-language") ?? "",
      );
      return c.html(buildLandingHtml(BUILD_INFO as unknown as Record<string, string>, FIELD_COUNT, lang), 200, LANDING_HTML_HEADERS);
    }
    const liveAllowReg = runtimeConfigHolder
      ? (await runtimeConfigHolder.get()).allow_self_registration
      : allowSelfRegistration;
    return c.json({
      service: BUILD_INFO.service,
      design_philosophy: "Horizontal-Vertical Weaving",
      api_version: API_VERSION,
      schema_version: SCHEMA_VERSION,
      field_count: FIELD_COUNT,
      runtime: RUNTIME_NAME,
      allow_self_registration: liveAllowReg,
      build: { ...BUILD_INFO },
      endpoints: {
        root: "/",
        health: `/${API_VERSION}/health`,
        mcp: "/mcp",
        internal_api: `/api/${API_VERSION}`,
        internal_api_submit: `/api/${API_VERSION}/pages/submit`,
        internal_api_tags: `/api/${API_VERSION}/tags`,
        skill_download: "/download/skill.zip",
        skill_installer: "/download/install_skill.py",
      },
    });
  });

  app.get(`/${API_VERSION}/health`, (c) => {
    const started = performance.now();
    const elapsedMs = performance.now() - started;
    const probeErrorCount = PROBE_ERROR_COUNT - PROBE_EXPECTED_ERROR_COUNT;
    const contractSelfCheck = PROBE_ERROR_COUNT === PROBE_EXPECTED_ERROR_COUNT ? "pass" : "fail";
    const probeMs = Math.round(elapsedMs * 1000) / 1000;
    const accept = (c.req.header("accept") ?? "").toLowerCase();
    if (accept.includes("text/html")) {
      const lang = resolveUiLang(
        "",
        c.req.header("cookie") ?? "",
        c.req.header("accept-language") ?? "",
      );
      return c.html(
        buildHealthHtml({
          status: "ok",
          service: BUILD_INFO.service,
          apiVersion: API_VERSION,
          schemaVersion: SCHEMA_VERSION,
          commitShort: BUILD_INFO.commit_short,
          runtime: RUNTIME_NAME,
          fieldCount: FIELD_COUNT,
          probeErrorCount,
          probeExpectedErrorCount: PROBE_EXPECTED_ERROR_COUNT,
          contractSelfCheck,
          probeMs,
          lang,
        }),
        200,
        LANDING_HTML_HEADERS,
      );
    }
    return c.json({
      status: "ok",
      service: BUILD_INFO.service,
      api_version: API_VERSION,
      schema_version: SCHEMA_VERSION,
      commit_short: BUILD_INFO.commit_short,
      runtime: RUNTIME_NAME,
      field_count: FIELD_COUNT,
      probe_error_count: probeErrorCount,
      probe_expected_error_count: PROBE_EXPECTED_ERROR_COUNT,
      contract_self_check: contractSelfCheck,
      probe_ms: probeMs,
    });
  });

  // ---- Admin & Dashboard UI ----

  app.get("/admin", async (c) => {
    if (userStore) {
      const cfg = runtimeConfigHolder ? await runtimeConfigHolder.get() : null;
      const effectiveBootstrap = cfg ? cfg.bootstrap_admin_emails : bootstrapAdminEmails;
      let userCount = 0;
      try {
        userCount = await userStore.countUsers();
      } catch {
        userCount = 0;
      }
      if (userCount === 0 && effectiveBootstrap.length === 0) {
        return c.text(
          "Admin setup is disabled: configure BOOTSTRAP_ADMIN_EMAILS before opening /admin.",
          403,
          LANDING_HTML_HEADERS,
        );
      }
    }
    const lang = resolveLang(c);
    return c.html(buildAdminHtml(lang), 200, uiHeaders(c, lang));
  });

  app.get("/dash", (c) => {
    const lang = resolveLang(c);
    return c.html(buildDashHtml(lang), 200, uiHeaders(c, lang));
  });

  // ---- OAuth 2.1 Discovery & Flows ----

  app.get("/.well-known/oauth-protected-resource", async (c) => {
    const origin = await resolveOAuthOrigin(c);
    return c.json({
      resource: `${origin}/mcp`,
      authorization_servers: [origin],
      bearer_methods_supported: ["header"],
      scopes_supported: ["mcp"],
      service_documentation: origin,
      logo_uri: `${origin}/icon.png`,
    });
  });

  app.get("/.well-known/oauth-authorization-server", async (c) => {
    const origin = await resolveOAuthOrigin(c);
    return c.json({
      issuer: origin,
      authorization_endpoint: `${origin}/oauth/authorize`,
      token_endpoint: `${origin}/oauth/token`,
      registration_endpoint: `${origin}/oauth/register`,
      response_types_supported: ["code"],
      grant_types_supported: ["authorization_code"],
      token_endpoint_auth_methods_supported: [
        "client_secret_post",
        "client_secret_basic",
        "none",
      ],
      code_challenge_methods_supported: ["S256"],
      scopes_supported: ["mcp"],
      service_documentation: origin,
      logo_uri: `${origin}/icon.png`,
    });
  });

  app.get("/oauth/authorize", async (c) => {
    const lang = resolveLang(c);
    if (!userStore) {
      return c.html(buildOAuthErrorHtml(lang, "User store is not configured."), 503);
    }
    const clientId = c.req.query("client_id") ?? "";
    const redirectUri = c.req.query("redirect_uri") ?? "";
    const responseType = c.req.query("response_type") ?? "";
    const state = c.req.query("state") ?? "";
    const scope = c.req.query("scope") ?? "mcp";
    const codeChallenge = c.req.query("code_challenge") ?? "";
    const codeChallengeMethod = c.req.query("code_challenge_method") ?? "";

    const [client, err] = await validateAuthorizeRequest({ userStore, clientId, redirectUri, responseType, codeChallenge, codeChallengeMethod });
    if (!client) {
      return c.html(
        buildOAuthErrorHtml(lang, err || "Invalid OAuth request."),
        400,
        LANDING_HTML_HEADERS,
      );
    }
    return c.html(
      buildOAuthAuthorizeHtml({
        lang,
        clientId: client.client_id,
        clientName: client.client_name,
        redirectUri,
        responseType,
        state,
        scope,
        codeChallenge,
        codeChallengeMethod,
      }),
      200,
      LANDING_HTML_HEADERS,
    );
  });

  app.post("/oauth/authorize", async (c) => {
    const lang = resolveLang(c);
    if (!userStore) {
      return c.html(buildOAuthErrorHtml(lang, "User store is not configured."), 503);
    }
    const form = await c.req.parseBody();
    const clientId = String(form.client_id ?? "");
    const redirectUri = String(form.redirect_uri ?? "");
    const responseType = String(form.response_type ?? "");
    const state = String(form.state ?? "");
    const scope = String(form.scope ?? "mcp");
    const codeChallenge = String(form.code_challenge ?? "");
    const codeChallengeMethod = String(form.code_challenge_method ?? "");
    const email = String(form.email ?? "");
    const password = String(form.password ?? "");

    const [client, err] = await validateAuthorizeRequest({ userStore, clientId, redirectUri, responseType, codeChallenge, codeChallengeMethod });
    if (!client) {
      return c.html(
        buildOAuthErrorHtml(lang, err || "Invalid OAuth request."),
        400,
        LANDING_HTML_HEADERS,
      );
    }
    const [code, authErr] = await authorizeWithCredentials({
      userStore,
      client,
      email,
      password,
      redirectUri,
      scope,
      codeChallenge,
      codeChallengeMethod,
    });
    if (!code) {
      return c.html(
        buildOAuthAuthorizeHtml({
          lang,
          clientId: client.client_id,
          clientName: client.client_name,
          redirectUri,
          responseType,
          state,
          scope,
          codeChallenge,
          codeChallengeMethod,
          errorMessage: authErr || "Invalid credentials.",
        }),
        401,
        LANDING_HTML_HEADERS,
      );
    }
    const target = new URL(redirectUri);
    target.searchParams.append("code", code);
    if (state) target.searchParams.append("state", state);
    return c.redirect(target.toString(), 302);
  });

  app.post("/oauth/token", async (c) => {
    if (!userStore) return c.json({ error: "server_error" }, 503);
    const ctype = (c.req.header("content-type") ?? "").toLowerCase();
    let params: Record<string, string> = {};
    if (ctype.includes("application/json")) {
      const raw = await c.req.json().catch(() => ({}));
      if (raw && typeof raw === "object" && !Array.isArray(raw)) {
        for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
          params[k] = String(v ?? "");
        }
      }
    } else {
      const form = await c.req.parseBody();
      for (const [k, v] of Object.entries(form)) {
        params[k] = String(v ?? "");
      }
    }
    let clientId = params.client_id ?? "";
    let clientSecret = params.client_secret ?? "";
    const authHeader = c.req.header("authorization") ?? "";
    if (authHeader.toLowerCase().startsWith("basic ")) {
      try {
        const decoded = atob(authHeader.slice(6).trim());
        const colon = decoded.indexOf(":");
        if (colon >= 0) {
          clientId = clientId || decoded.slice(0, colon);
          clientSecret = clientSecret || decoded.slice(colon + 1);
        }
      } catch {
        // ignore malformed Basic header
      }
    }
    const [payload, status] = await exchangeAuthorizationCode({
      userStore,
      grantType: params.grant_type ?? "",
      code: params.code ?? "",
      redirectUri: params.redirect_uri ?? "",
      clientId,
      clientSecret,
      codeVerifier: params.code_verifier ?? "",
    });
    return c.json(payload, status as 200, {
      "Cache-Control": "no-store",
      Pragma: "no-cache",
    });
  });

  app.post("/oauth/register", async (c) => {
    if (!userStore) return c.json({ error: "server_error" }, 503);
    let body: unknown;
    try {
      body = await c.req.json();
    } catch {
      return c.json({ error: "invalid_client_metadata" }, 400);
    }
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      return c.json({ error: "invalid_client_metadata" }, 400);
    }
    const obj = body as Record<string, unknown>;
    const uris = Array.isArray(obj.redirect_uris) ? obj.redirect_uris.map(String) : [];
    const [payload, status] = await registerDynamicOAuthClient(
      userStore,
      String(obj.client_name || "MCP Client"),
      uris,
    );
    return c.json(payload, status as 200);
  });

  // ---- Skill ZIP & SEO/GEO ----

  app.get("/download/skill.zip", () => {
    const bytes = buildSkillZipBytes();
    return new Response(bytes as unknown as BodyInit, {
      status: 200,
      headers: {
        "Content-Type": "application/zip",
        "Content-Disposition": 'attachment; filename="skill.zip"',
        "Cache-Control": "public, max-age=300",
      },
    });
  });

  app.get("/download/install_skill.py", () => {
    const scriptText = SKILL_FILES["memit/scripts/install_skill.py"];
    if (!scriptText) {
      return new Response("Skill installer not bundled.", { status: 404 });
    }
    return new Response(scriptText, {
      status: 200,
      headers: {
        "Content-Type": "text/x-python; charset=utf-8",
        "Content-Disposition": 'inline; filename="install_skill.py"',
        "Cache-Control": "public, max-age=300",
      },
    });
  });

  const seoOrigin = resolvePublicOrigin(publicBaseUrl);

  app.get("/llms.txt", () =>
    new Response(buildLlmsTxt(seoOrigin), {
      status: 200,
      headers: {
        "Content-Type": "text/markdown; charset=utf-8",
        "Cache-Control": "public, max-age=300",
      },
    }),
  );

  app.get("/llms-full.txt", () =>
    new Response(buildLlmsFullTxt(seoOrigin, FIELD_COUNT, API_VERSION, SCHEMA_VERSION), {
      status: 200,
      headers: {
        "Content-Type": "text/markdown; charset=utf-8",
        "Cache-Control": "public, max-age=300",
      },
    }),
  );

  app.get("/robots.txt", () =>
    new Response(buildRobotsTxt(seoOrigin), {
      status: 200,
      headers: {
        "Content-Type": "text/plain; charset=utf-8",
        "Cache-Control": "public, max-age=300",
      },
    }),
  );

  app.get("/sitemap.xml", () =>
    new Response(buildSitemapXml(seoOrigin), {
      status: 200,
      headers: {
        "Content-Type": "application/xml; charset=utf-8",
        "Cache-Control": "public, max-age=300",
      },
    }),
  );

  app.get("/og-image.webp", () =>
    new Response(getOgImageBytes() as unknown as BodyInit, {
      status: 200,
      headers: {
        "Content-Type": "image/webp",
        "Cache-Control": "public, max-age=86400",
      },
    }),
  );

  const serveBrandIcon = () =>
    new Response(brandIconSvg(), {
      status: 200,
      headers: {
        "Content-Type": "image/svg+xml; charset=utf-8",
        "Cache-Control": "public, max-age=86400",
      },
    });
  app.get("/icon.svg", serveBrandIcon);
  app.get("/favicon.svg", serveBrandIcon);

  app.get("/icon.png", () =>
    new Response(getIconPngBytes() as unknown as BodyInit, {
      status: 200,
      headers: {
        "Content-Type": "image/png",
        "Cache-Control": "public, max-age=86400",
      },
    }),
  );

  app.get("/apple-touch-icon.png", () =>
    new Response(getAppleTouchIconPngBytes() as unknown as BodyInit, {
      status: 200,
      headers: {
        "Content-Type": "image/png",
        "Cache-Control": "public, max-age=86400",
      },
    }),
  );

  app.get("/favicon.ico", () =>
    new Response(getFaviconIcoBytes() as unknown as BodyInit, {
      status: 200,
      headers: {
        "Content-Type": "image/x-icon",
        "Cache-Control": "public, max-age=86400",
      },
    }),
  );

  // ---- Internal API (/api/v1/*) ----

  const internalApi = buildInternalApiApp({
    storage,
    emailStore,
    queryStore,
    blobs,
    reviewer,
    vectorIndex,
    userStore,
    bootstrapAdminEmails,
    allowSelfRegistration,
    minPasswordLength,
    breachChecker,
    mailer,
    emailTokenSecret,
    publicBaseUrl,
    allowedEmailSenders,
    runtimeConfigHolder,
    llmTestPoster,
    jmapTransport,
  });
  app.route(`/api/${API_VERSION}`, internalApi);

  // ---- Stateless MCP Endpoint (/mcp) ----

  const mcpHandler = createWikiMcpHttpHandler({
    storage,
    emailStore,
    queryStore,
    blobs,
    reviewer,
    vectorIndex,
    userStore,
    runtimeConfigHolder,
    allowSelfRegistration,
    publicBaseUrl,
    scorer,
    db,
  });

  app.all("/mcp", async (c) => mcpHandler(c.req.raw, c.get("security")));

  return app;
}

function createWorkerVectorIndex(env: WorkerEnv): VectorIndex {
  if (!env.AI || !env.VECTORIZE) return new NullVectorIndex();
  return new CloudflareVectorIndex(new WorkersAiEmbeddingProvider(env.AI), env.VECTORIZE);
}

function buildEnvConfigDefaults(env: WorkerEnv): EnvConfigDefaults {
  return {
    llm_base_url: readEnvStr(env, "LLM_BASE_URL"),
    llm_model: readEnvStr(env, "LLM_MODEL"),
    llm_api_key: readEnvStr(env, "LLM_API_KEY"),
    allow_self_registration: readBoolEnv(env, "ALLOW_SELF_REGISTRATION", true),
    email_allowed_senders: readEnvStr(env, "EMAIL_ALLOWED_SENDERS")
      .split(",")
      .map((s) => s.trim().toLowerCase())
      .filter(Boolean),
    public_base_url: readEnvStr(env, "PUBLIC_BASE_URL").replace(/\/+$/, ""),
    memit_email_token_secret: readEnvStr(env, "MEMIT_EMAIL_TOKEN_SECRET"),
    jmap_session_url: readEnvStr(env, "JMAP_SESSION_URL"),
    jmap_username: readEnvStr(env, "JMAP_USERNAME"),
    jmap_password: readEnvStr(env, "JMAP_PASSWORD"),
    jmap_from_email: readEnvStr(env, "JMAP_FROM_EMAIL"),
    password_min_length: resolveMinPasswordLength(readEnvStr(env, "PASSWORD_MIN_LENGTH") || null),
    force_https_redirect: readBoolEnv(env, "FORCE_HTTPS_REDIRECT", true),
    oidc_issuer: readEnvStr(env, "OIDC_ISSUER"),
    oidc_audience: readEnvStr(env, "OIDC_AUDIENCE"),
    oidc_jwks_url: readEnvStr(env, "OIDC_JWKS_URL"),
    oidc_algorithms: (readEnvStr(env, "OIDC_ALGORITHMS") || "RS256,ES256,PS256")
      .split(",")
      .map((a) => a.trim())
      .filter(Boolean),
    oidc_actor_claim: readEnvStr(env, "OIDC_ACTOR_CLAIM") || "sub",
    oidc_roles_claim: readEnvStr(env, "OIDC_ROLES_CLAIM") || "groups",
    oidc_provider_name: readEnvStr(env, "OIDC_PROVIDER_NAME") || "oidc",
    scorer_base_url:
      readEnvStr(env, "SCORER_BASE_URL") || "https://generativelanguage.googleapis.com",
    // [ACCEPTANCE]: 8. The LLM endpoint and model are configurable through an OpenAI-compatible interface.
    scorer_model: readEnvStr(env, "SCORER_MODEL") || DEFAULT_SCORER_MODEL,
    scorer_api_key: readEnvStr(env, "SCORER_API_KEY"),
    scorer_batch_size: Number.parseInt(readEnvStr(env, "SCORER_BATCH_SIZE") || "10", 10) || 10,
    max_asset_size_mb: resolveMaxAssetSizeMb(readEnvStr(env, "MAX_ASSET_SIZE_MB") || null),
    mcp_max_asset_size_mb: resolveMcpMaxAssetSizeMb(readEnvStr(env, "MCP_MAX_ASSET_SIZE_MB") || null),
    bootstrap_admin_emails: readBootstrapAdminEmails(env),
  };
}

export function createWorkerApp(env: WorkerEnv): Hono<{ Variables: AppVariables }> {
  const storage = new D1WikiStorage(env.WIKI_DB);
  const emailStore = new D1EmailAssetStore(env.WIKI_DB);
  const queryStore = new D1QueryStore(env.WIKI_DB);
  const userStore = new D1UserStore(env.WIKI_DB);
  const settingsStore = new D1SettingsStore(env.WIKI_DB);
  const blobs: BlobStore = env.WIKI_BLOBS ? new R2BlobStore(env.WIKI_BLOBS) : new MemoryBlobStore();

  const runtimeConfig = new RuntimeConfigHolder(buildEnvConfigDefaults(env), settingsStore);
  const poster = new FetchJsonPoster();
  const jmapTransport = new FetchJmapTransport();

  const reviewer = new DynamicOpenAiContentReviewer({ configProvider: async () => {
      const cfg = await runtimeConfig.get();
      return [cfg.llm_base_url, cfg.llm_model, cfg.llm_api_key];
    }, poster, maxRetries: 2, timeoutSeconds: 180 });

  const scorer = new DynamicGeminiDecisionsScorer(async () => {
    const cfg = await runtimeConfig.get();
    return [cfg.scorer_base_url, cfg.scorer_model, cfg.scorer_api_key];
  }, poster, 20);

  const adapters: IdentityAdapter[] = [new LocalTokenIdentityAdapter(userStore)];
  const staticMap = parseStaticTokens(readEnvStr(env, "AUTH_TOKENS_JSON"));
  if (staticMap.size > 0) {
    adapters.push(new StaticTokenIdentityAdapter(staticMap));
  }
  adapters.push(new DynamicOidcIdentityAdapter(runtimeConfig, userStore, storage));

  return buildApp({
    identityAdapter: new ChainIdentityAdapter(adapters),
    storage,
    emailStore,
    queryStore,
    blobs,
    reviewer,
    trustedIpHeaders: CLOUDFLARE_TRUSTED_IP_HEADERS,
    vectorIndex: createWorkerVectorIndex(env),
    userStore,
    bootstrapAdminEmails: readBootstrapAdminEmails(env),
    allowSelfRegistration: readBoolEnv(env, "ALLOW_SELF_REGISTRATION", true),
    forceHttpsRedirect: readBoolEnv(env, "FORCE_HTTPS_REDIRECT", true),
    minPasswordLength: resolveMinPasswordLength(readEnvStr(env, "PASSWORD_MIN_LENGTH") || null),
    breachChecker: new PasswordBreachChecker(new FetchTextGetter()),
    mailer: null,
    emailTokenSecret: readEnvStr(env, "MEMIT_EMAIL_TOKEN_SECRET"),
    publicBaseUrl: readEnvStr(env, "PUBLIC_BASE_URL"),
    allowedEmailSenders: [],
    runtimeConfigHolder: runtimeConfig,
    llmTestPoster: poster,
    jmapTransport,
    scorer,
    db: env.WIKI_DB,
  });
}

async function readStreamBytes(
  stream: ReadableStream<Uint8Array>,
  maxBytes: number = MAX_RAW_EMAIL_BYTES,
): Promise<Uint8Array> {
  const reader = stream.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value) {
        total += value.byteLength;
        if (total > maxBytes) {
          await reader.cancel().catch(() => {});
          throw new EmailIngestionRejectedError(
            `Raw email exceeds maximum size (${maxBytes} bytes).`,
          );
        }
        chunks.push(value);
      }
    }
  } finally {
    reader.releaseLock();
  }
  const merged = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return merged;
}

export default {
  async fetch(request: Request, env: WorkerEnv, ctx: ExecutionContext): Promise<Response> {
    const app = createWorkerApp(env);
    return app.fetch(request, env, ctx);
  },

  async email(
    message: ForwardableEmailMessage,
    env: WorkerEnv,
    _ctx: ExecutionContext,
  ): Promise<void> {
    await ensureD1Migrations(env.WIKI_DB);
    const envelopeFrom = String(message.from || "");
    const envelopeTo = String(message.to || "");
    const emailStore = new D1EmailAssetStore(env.WIKI_DB);
    const settingsStore = new D1SettingsStore(env.WIKI_DB);
    const blobs: BlobStore = env.WIKI_BLOBS ? new R2BlobStore(env.WIKI_BLOBS) : new MemoryBlobStore();
    const runtimeConfig = new RuntimeConfigHolder(buildEnvConfigDefaults(env), settingsStore);
    const allowedSenders = (await runtimeConfig.get()).email_allowed_senders;

    if (!isSenderAllowed(envelopeFrom, allowedSenders)) {
      console.warn(`Rejected email from unauthorized sender '${envelopeFrom}'`);
      return;
    }
    if (typeof message.rawSize === "number" && message.rawSize > MAX_RAW_EMAIL_BYTES) {
      console.warn(`Rejected oversized email (${message.rawSize} bytes) from '${envelopeFrom}'`);
      return;
    }
    try {
      const rawBytes = await readStreamBytes(message.raw, MAX_RAW_EMAIL_BYTES);
      await ingestRawEmail({
        emailStore,
        blobs,
        rawEml: rawBytes,
        envelopeFrom,
        envelopeTo,
        allowedSenders,
      });
    } catch (err) {
      if (err instanceof EmailIngestionRejectedError) {
        console.warn(`Rejected email from '${envelopeFrom}': ${(err instanceof Error ? err.message : String(err))}`);
      } else {
        throw err;
      }
    }
  },

  async scheduled(
    _controller: ScheduledController,
    env: WorkerEnv,
    _ctx: ExecutionContext,
  ): Promise<void> {
    await ensureD1Migrations(env.WIKI_DB);
    const storage = new D1WikiStorage(env.WIKI_DB);
    const queryStore = new D1QueryStore(env.WIKI_DB);
    const userStore = new D1UserStore(env.WIKI_DB);
    const record = await runAndRecordHealthScan({
      storage,
      queryStore,
      principal: ANONYMOUS_PRINCIPAL,
      sourceIp: null,
      triggerSource: "cron",
      asOfDate: null,
      vectorIndex: createWorkerVectorIndex(env),
      repairVectors: true,
      scanAll: true,
    });
    try {
      await userStore.purgeExpiredTokens(utcNowIso());
    } catch (err) {
      console.warn("Scheduled expired-token purge failed:", err);
    }
    try {
      const cleanupSummary = await cleanupOrphanAssets({
        db: env.WIKI_DB,
        emailStore: new D1EmailAssetStore(env.WIKI_DB),
        blobs: env.WIKI_BLOBS ? new R2BlobStore(env.WIKI_BLOBS) : new MemoryBlobStore(),
        nowIso: utcNowIso(),
      });
      if (cleanupSummary.scanned_count > 0) {
        console.info(
          `Scheduled orphan asset cleanup: scanned=${cleanupSummary.scanned_count} deleted=${cleanupSummary.deleted_count} retained=${cleanupSummary.retained_count}`,
        );
      }
    } catch (err) {
      console.warn("Scheduled orphan asset cleanup failed:", err);
    }
    try {
      const runtimeConfig = new RuntimeConfigHolder(
        buildEnvConfigDefaults(env),
        new D1SettingsStore(env.WIKI_DB),
      );
      const cfg = await runtimeConfig.get();
      const scorer = new DynamicGeminiDecisionsScorer(
        async () => [cfg.scorer_base_url, cfg.scorer_model, cfg.scorer_api_key],
        new FetchJsonPoster(),
        20,
      );
      const scoreSummary = await runScheduledPageScoringBatch({
        db: env.WIKI_DB,
        scorer,
        batchSize: cfg.scorer_batch_size,
        nowIso: utcNowIso(),
      });
      console.info(
        `Scheduled page scoring batch: scored=${scoreSummary.scored_count} failed=${scoreSummary.failed_count} skipped_unconfigured=${scoreSummary.skipped_unconfigured}`,
      );
    } catch (err) {
      console.warn("Scheduled page scoring batch failed:", err);
    }
    console.info(
      `Scheduled health scan ${record.run_id} persisted: scanned=${record.scanned_page_count} past_review=${record.past_review_by_count} broken=${record.broken_inclusion_count} isolated=${record.isolated_page_count}`,
    );
  },
};
