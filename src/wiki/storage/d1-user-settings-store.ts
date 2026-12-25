/**
 * Cloudflare D1 UserStore, SiteSettingsStore, and RuntimeConfigHolder.
 */

import { ensureD1Migrations } from "./migrations";
import { DEFAULT_SCORER_MODEL } from "../scorer";
import {
  DuplicateEmailError,
  type OAuthClientRecord,
  type OAuthCodeRecord,
  type TokenKind,
  type UserRecord,
  type UserStatus,
  type UserStore,
  type UserTokenRecord,
} from "./types";

export const DEFAULT_MIN_PASSWORD_LENGTH = 12;
export const MIN_PASSWORD_LENGTH_FLOOR = 12;
export const MIN_PASSWORD_LENGTH_CEILING = 128;
export const MAX_PASSWORD_LENGTH = 256;

export const DEFAULT_MAX_ASSET_SIZE_MB = 5;
export const MIN_MAX_ASSET_SIZE_MB = 1;
export const MAX_MAX_ASSET_SIZE_MB = 50;

export const DEFAULT_MCP_MAX_ASSET_SIZE_MB = 2;
export const MIN_MCP_MAX_ASSET_SIZE_MB = 1;
export const MAX_MCP_MAX_ASSET_SIZE_MB = 10;

export function resolveMaxAssetSizeMb(raw: unknown): number {
  if (raw === null || raw === undefined) return DEFAULT_MAX_ASSET_SIZE_MB;
  const s = String(raw).trim();
  if (!/^\d+$/.test(s)) return DEFAULT_MAX_ASSET_SIZE_MB;
  const val = Number(s);
  if (val >= MIN_MAX_ASSET_SIZE_MB && val <= MAX_MAX_ASSET_SIZE_MB) {
    return val;
  }
  return DEFAULT_MAX_ASSET_SIZE_MB;
}

export function resolveMcpMaxAssetSizeMb(raw: unknown): number {
  if (raw === null || raw === undefined) return DEFAULT_MCP_MAX_ASSET_SIZE_MB;
  const s = String(raw).trim();
  if (!/^\d+$/.test(s)) return DEFAULT_MCP_MAX_ASSET_SIZE_MB;
  const val = Number(s);
  if (val >= MIN_MCP_MAX_ASSET_SIZE_MB && val <= MAX_MCP_MAX_ASSET_SIZE_MB) {
    return val;
  }
  return DEFAULT_MCP_MAX_ASSET_SIZE_MB;
}

export function resolveMinPasswordLength(raw: unknown): number {
  if (raw === null || raw === undefined) return DEFAULT_MIN_PASSWORD_LENGTH;
  const s = String(raw).trim();
  if (!/^\d+$/.test(s)) return DEFAULT_MIN_PASSWORD_LENGTH;
  const val = Number(s);
  if (val >= MIN_PASSWORD_LENGTH_FLOOR && val <= MIN_PASSWORD_LENGTH_CEILING) {
    return val;
  }
  return DEFAULT_MIN_PASSWORD_LENGTH;
}

export const SETTING_KEYS = new Set<string>([
  "llm_base_url",
  "llm_model",
  "llm_api_key",
  "allow_self_registration",
  "email_allowed_senders",
  "public_base_url",
  "memit_email_token_secret",
  "jmap_session_url",
  "jmap_username",
  "jmap_password",
  "jmap_from_email",
  "password_min_length",
  "force_https_redirect",
  "oidc_issuer",
  "oidc_audience",
  "oidc_jwks_url",
  "oidc_algorithms",
  "oidc_actor_claim",
  "oidc_roles_claim",
  "oidc_provider_name",
  "scorer_base_url",
  "scorer_model",
  "scorer_api_key",
  "scorer_batch_size",
  "max_asset_size_mb",
  "mcp_max_asset_size_mb",
]);

export interface EnvConfigDefaults {
  readonly llm_base_url: string;
  readonly llm_model: string;
  readonly llm_api_key: string;
  readonly allow_self_registration: boolean;
  readonly email_allowed_senders: readonly string[];
  readonly public_base_url: string;
  readonly memit_email_token_secret?: string;
  readonly jmap_session_url?: string;
  readonly jmap_username?: string;
  readonly jmap_password?: string;
  readonly jmap_from_email?: string;
  readonly password_min_length?: number;
  readonly bootstrap_admin_emails?: readonly string[];
  readonly force_https_redirect?: boolean;
  readonly oidc_issuer?: string;
  readonly oidc_audience?: string;
  readonly oidc_jwks_url?: string;
  readonly oidc_algorithms?: readonly string[];
  readonly oidc_actor_claim?: string;
  readonly oidc_roles_claim?: string;
  readonly oidc_provider_name?: string;
  readonly scorer_base_url?: string;
  readonly scorer_model?: string;
  readonly scorer_api_key?: string;
  readonly scorer_batch_size?: number;
  readonly max_asset_size_mb?: number;
  readonly mcp_max_asset_size_mb?: number;
}

export interface RuntimeSiteConfig {
  readonly llm_base_url: string;
  readonly llm_model: string;
  readonly llm_api_key: string;
  readonly llm_api_key_source: string;
  readonly allow_self_registration: boolean;
  readonly email_allowed_senders: readonly string[];
  readonly public_base_url: string;
  readonly memit_email_token_secret: string;
  readonly memit_email_token_secret_source: string;
  readonly jmap_session_url: string;
  readonly jmap_username: string;
  readonly jmap_password: string;
  readonly jmap_password_source: string;
  readonly jmap_from_email: string;
  readonly password_min_length: number;
  readonly bootstrap_admin_emails: readonly string[];
  readonly force_https_redirect: boolean;
  readonly oidc_issuer: string;
  readonly oidc_audience: string;
  readonly oidc_jwks_url: string;
  readonly oidc_algorithms: readonly string[];
  readonly oidc_actor_claim: string;
  readonly oidc_roles_claim: string;
  readonly oidc_provider_name: string;
  readonly scorer_base_url: string;
  readonly scorer_model: string;
  readonly scorer_api_key: string;
  readonly scorer_api_key_source: string;
  readonly scorer_batch_size: number;
  readonly max_asset_size_mb: number;
  readonly mcp_max_asset_size_mb: number;
}

export interface SiteSettingsStore {
  ensureSchema(): Promise<void>;
  getAll(): Promise<Record<string, string>>;
  setMany(updates: Record<string, string>, updatedAt: string): Promise<void>;
}

export function maskSecret(value: string): string {
  const cleaned = value.trim();
  if (!cleaned) return "";
  if (cleaned.length <= 8) return "****";
  return `${cleaned.slice(0, 3)}****${cleaned.slice(-4)}`;
}

export function parseBoolSetting(raw: string, defaultVal: boolean): boolean {
  const cleaned = raw.trim().toLowerCase();
  if (!cleaned) return defaultVal;
  return !["false", "0", "no", "off"].includes(cleaned);
}

export function parseCsvSetting(raw: string): string[] {
  return raw
    .split(",")
    .map((item) => item.trim().toLowerCase())
    .filter((item) => item.length > 0);
}

function resolveSecret(dbVal: string, envVal: string): [string, string] {
  const dbClean = dbVal.trim();
  const envClean = envVal.trim();
  if (dbClean) return [dbClean, "database"];
  if (envClean) return [envClean, "secret"];
  return ["", "none"];
}

function resolveStr(
  dbSettings: Record<string, string>,
  key: string,
  envVal: string,
  stripSlash = false,
): string {
  const val = key in dbSettings ? dbSettings[key].trim() : envVal.trim();
  return stripSlash ? val.replace(/\/+$/, "") : val;
}

export function resolveRuntimeConfig(
  envDefaults: EnvConfigDefaults,
  dbSettings: Record<string, string>,
): RuntimeSiteConfig {
  const [effectiveKey, keySource] = resolveSecret(
    dbSettings.llm_api_key ?? "",
    envDefaults.llm_api_key,
  );
  const [emailSecret, emailSecretSource] = resolveSecret(
    dbSettings.memit_email_token_secret ?? "",
    envDefaults.memit_email_token_secret ?? "",
  );
  const [jmapPassword, jmapPasswordSource] = resolveSecret(
    dbSettings.jmap_password ?? "",
    envDefaults.jmap_password ?? "",
  );
  const [scorerApiKey, scorerApiKeySource] = resolveSecret(
    dbSettings.scorer_api_key ?? "",
    envDefaults.scorer_api_key ?? "",
  );

  const baseUrl =
    dbSettings.llm_base_url && dbSettings.llm_base_url.trim()
      ? dbSettings.llm_base_url.trim().replace(/\/+$/, "")
      : envDefaults.llm_base_url.trim().replace(/\/+$/, "");

  const model =
    dbSettings.llm_model && dbSettings.llm_model.trim()
      ? dbSettings.llm_model.trim()
      : envDefaults.llm_model.trim();

  const allowReg =
    "allow_self_registration" in dbSettings
      ? parseBoolSetting(dbSettings.allow_self_registration, envDefaults.allow_self_registration)
      : envDefaults.allow_self_registration;

  const allowedSenders =
    "email_allowed_senders" in dbSettings
      ? parseCsvSetting(dbSettings.email_allowed_senders)
      : [...envDefaults.email_allowed_senders];

  const publicBase = resolveStr(dbSettings, "public_base_url", envDefaults.public_base_url, true);
  const bootstrapAdmins = [...(envDefaults.bootstrap_admin_emails ?? [])];
  const defaultForceHttps = envDefaults.force_https_redirect ?? true;
  const forceHttps =
    "force_https_redirect" in dbSettings
      ? parseBoolSetting(dbSettings.force_https_redirect, defaultForceHttps)
      : defaultForceHttps;

  const minPwLen =
    dbSettings.password_min_length && dbSettings.password_min_length.trim()
      ? resolveMinPasswordLength(dbSettings.password_min_length.trim())
      : (envDefaults.password_min_length ?? DEFAULT_MIN_PASSWORD_LENGTH);

  const defaultOidcAlgs = envDefaults.oidc_algorithms ?? ["RS256", "ES256", "PS256"];
  const rawOidcAlgs = resolveStr(dbSettings, "oidc_algorithms", defaultOidcAlgs.join(","));
  const oidcAlgs = rawOidcAlgs
    .split(",")
    .map((a) => a.trim())
    .filter(Boolean);

  const rawBatch = Number.parseInt(
    resolveStr(dbSettings, "scorer_batch_size", String(envDefaults.scorer_batch_size ?? 10)),
    10,
  );
  const scorerBatchSize = Number.isFinite(rawBatch) ? Math.min(50, Math.max(1, rawBatch)) : 10;

  const maxAssetSizeMb =
    dbSettings.max_asset_size_mb && dbSettings.max_asset_size_mb.trim()
      ? resolveMaxAssetSizeMb(dbSettings.max_asset_size_mb.trim())
      : resolveMaxAssetSizeMb(envDefaults.max_asset_size_mb);

  const mcpMaxAssetSizeMb =
    dbSettings.mcp_max_asset_size_mb && dbSettings.mcp_max_asset_size_mb.trim()
      ? resolveMcpMaxAssetSizeMb(dbSettings.mcp_max_asset_size_mb.trim())
      : resolveMcpMaxAssetSizeMb(envDefaults.mcp_max_asset_size_mb);

  return {
    llm_base_url: baseUrl,
    llm_model: model,
    llm_api_key: effectiveKey,
    llm_api_key_source: keySource,
    allow_self_registration: allowReg,
    email_allowed_senders: allowedSenders,
    public_base_url: publicBase,
    memit_email_token_secret: emailSecret,
    memit_email_token_secret_source: emailSecretSource,
    jmap_session_url: resolveStr(dbSettings, "jmap_session_url", envDefaults.jmap_session_url ?? ""),
    jmap_username: resolveStr(dbSettings, "jmap_username", envDefaults.jmap_username ?? ""),
    jmap_password: jmapPassword,
    jmap_password_source: jmapPasswordSource,
    jmap_from_email: resolveStr(dbSettings, "jmap_from_email", envDefaults.jmap_from_email ?? ""),
    password_min_length: minPwLen,
    bootstrap_admin_emails: bootstrapAdmins,
    force_https_redirect: forceHttps,
    oidc_issuer: resolveStr(dbSettings, "oidc_issuer", envDefaults.oidc_issuer ?? ""),
    oidc_audience: resolveStr(dbSettings, "oidc_audience", envDefaults.oidc_audience ?? ""),
    oidc_jwks_url: resolveStr(dbSettings, "oidc_jwks_url", envDefaults.oidc_jwks_url ?? ""),
    oidc_algorithms: oidcAlgs.length > 0 ? oidcAlgs : ["RS256", "ES256", "PS256"],
    oidc_actor_claim:
      resolveStr(dbSettings, "oidc_actor_claim", envDefaults.oidc_actor_claim ?? "sub") || "sub",
    oidc_roles_claim:
      resolveStr(dbSettings, "oidc_roles_claim", envDefaults.oidc_roles_claim ?? "groups") ||
      "groups",
    oidc_provider_name:
      resolveStr(dbSettings, "oidc_provider_name", envDefaults.oidc_provider_name ?? "oidc") ||
      "oidc",
    scorer_base_url:
      resolveStr(
        dbSettings,
        "scorer_base_url",
        envDefaults.scorer_base_url ?? "https://generativelanguage.googleapis.com",
        true,
      ) || "https://generativelanguage.googleapis.com",
    // [ACCEPTANCE]: 8. The LLM endpoint and model are configurable through an OpenAI-compatible interface.
    scorer_model:
      resolveStr(dbSettings, "scorer_model", envDefaults.scorer_model ?? DEFAULT_SCORER_MODEL) ||
      DEFAULT_SCORER_MODEL,
    scorer_api_key: scorerApiKey,
    scorer_api_key_source: scorerApiKeySource,
    scorer_batch_size: scorerBatchSize,
    max_asset_size_mb: maxAssetSizeMb,
    mcp_max_asset_size_mb: mcpMaxAssetSizeMb,
  };
}

export class D1SettingsStore implements SiteSettingsStore {
  constructor(private readonly db: D1Database) {}

  async ensureSchema(): Promise<void> {
    await ensureD1Migrations(this.db);
  }

  async getAll(): Promise<Record<string, string>> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare("SELECT setting_key, setting_value FROM site_settings")
      .all<{ setting_key: string; setting_value: string }>();
    const out: Record<string, string> = {};
    for (const row of res.results ?? []) {
      out[String(row.setting_key)] = String(row.setting_value);
    }
    return out;
  }

  async setMany(updates: Record<string, string>, updatedAt: string): Promise<void> {
    await ensureD1Migrations(this.db);
    const stmts: D1PreparedStatement[] = [];
    for (const [key, value] of Object.entries(updates)) {
      if (!SETTING_KEYS.has(key)) {
        throw new Error(`Unsupported site setting key: ${key}`);
      }
      stmts.push(
        this.db
          .prepare(
            `INSERT INTO site_settings (setting_key, setting_value, updated_at)
             VALUES (?, ?, ?)
             ON CONFLICT(setting_key) DO UPDATE SET
               setting_value = excluded.setting_value,
               updated_at = excluded.updated_at`,
          )
          .bind(key, value, updatedAt),
      );
    }
    if (stmts.length > 0) {
      await this.db.batch(stmts);
    }
  }
}

export class RuntimeConfigHolder {
  private loaded: boolean;
  private _current: RuntimeSiteConfig;

  constructor(
    private readonly envDefaults: EnvConfigDefaults,
    private readonly store: SiteSettingsStore | null,
  ) {
    this.loaded = store === null;
    this._current = resolveRuntimeConfig(envDefaults, {});
  }

  get current(): RuntimeSiteConfig {
    return this._current;
  }

  async get(): Promise<RuntimeSiteConfig> {
    if (!this.loaded && this.store !== null) {
      await this.reload();
    }
    return this._current;
  }

  async reload(): Promise<RuntimeSiteConfig> {
    if (this.store === null) {
      this.loaded = true;
      this._current = resolveRuntimeConfig(this.envDefaults, {});
      return this._current;
    }
    const dbSettings = await this.store.getAll();
    this.loaded = true;
    this._current = resolveRuntimeConfig(this.envDefaults, dbSettings);
    return this._current;
  }

  async update(updates: Record<string, string>, updatedAt: string): Promise<RuntimeSiteConfig> {
    if (this.store === null) {
      throw new Error("No SiteSettingsStore configured.");
    }
    await this.store.ensureSchema();
    await this.store.setMany(updates, updatedAt);
    return this.reload();
  }
}

function rowToUser(row: Record<string, unknown>): UserRecord {
  const rolesRaw = JSON.parse(String(row.roles_json ?? "[]")) as unknown[];
  const emailVerified =
    row.email_verified === undefined || row.email_verified === null
      ? true
      : Boolean(row.email_verified);

  return {
    user_id: String(row.user_id),
    email: String(row.email),
    display_name: String(row.display_name),
    password_hash: row.password_hash != null ? String(row.password_hash) : null,
    roles: new Set(rolesRaw.map(String)),
    status: String(row.status) as UserStatus,
    email_verified: emailVerified,
    created_at: String(row.created_at),
    updated_at: String(row.updated_at),
  };
}

function rowToToken(row: Record<string, unknown>): UserTokenRecord {
  return {
    token_id: String(row.token_id),
    user_id: String(row.user_id),
    name: String(row.name),
    token_kind: String(row.token_kind) as TokenKind,
    token_prefix: String(row.token_prefix),
    token_hash: String(row.token_hash),
    expires_at: row.expires_at != null ? String(row.expires_at) : null,
    last_used_at: row.last_used_at != null ? String(row.last_used_at) : null,
    revoked_at: row.revoked_at != null ? String(row.revoked_at) : null,
    created_at: String(row.created_at),
  };
}

function rowToOAuthClient(row: Record<string, unknown>): OAuthClientRecord {
  return {
    client_id: String(row.client_id),
    owner_user_id: row.owner_user_id != null ? String(row.owner_user_id) : null,
    client_name: String(row.client_name),
    client_secret_prefix: String(row.client_secret_prefix),
    client_secret_hash: String(row.client_secret_hash),
    redirect_uris_text: String(row.redirect_uris_text),
    revoked_at: row.revoked_at != null ? String(row.revoked_at) : null,
    created_at: String(row.created_at),
  };
}

function rowToOAuthCode(row: Record<string, unknown>): OAuthCodeRecord {
  return {
    code_hash: String(row.code_hash),
    client_id: String(row.client_id),
    user_id: String(row.user_id),
    redirect_uri: String(row.redirect_uri),
    scope: String(row.scope),
    code_challenge: String(row.code_challenge),
    code_challenge_method: String(row.code_challenge_method),
    expires_at: String(row.expires_at),
    used_at: row.used_at != null ? String(row.used_at) : null,
    created_at: String(row.created_at),
  };
}

export class D1UserStore implements UserStore {
  constructor(private readonly db: D1Database) {}

  async countUsers(): Promise<number> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare("SELECT COUNT(*) AS cnt FROM users")
      .first<{ cnt: number }>();
    return Number(row?.cnt ?? 0);
  }

  async getUserById(userId: string): Promise<UserRecord | null> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare("SELECT * FROM users WHERE user_id = ?")
      .bind(userId)
      .first<Record<string, unknown>>();
    return row ? rowToUser(row) : null;
  }

  async getUserByEmail(email: string): Promise<UserRecord | null> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare("SELECT * FROM users WHERE email = ?")
      .bind(email.trim().toLowerCase())
      .first<Record<string, unknown>>();
    return row ? rowToUser(row) : null;
  }

  async createUser(user: UserRecord): Promise<UserRecord> {
    await ensureD1Migrations(this.db);
    const rolesJson = JSON.stringify([...user.roles].sort());
    try {
      await this.db
        .prepare(
          `INSERT INTO users (
             user_id, email, display_name, password_hash,
             roles_json, status, email_verified, created_at, updated_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        )
        .bind(
          user.user_id,
          user.email.trim().toLowerCase(),
          user.display_name,
          user.password_hash,
          rolesJson,
          user.status,
          user.email_verified ? 1 : 0,
          user.created_at,
          user.updated_at,
        )
        .run();
    } catch (exc) {
      const msg = String(exc);
      if (msg.includes("UNIQUE") || msg.includes("PRIMARY KEY")) {
        throw new DuplicateEmailError(`Email '${user.email}' is already registered.`);
      }
      throw exc;
    }
    return user;
  }

  async createInitialAdminUser(user: UserRecord): Promise<UserRecord | null> {
    await ensureD1Migrations(this.db);
    const rolesJson = JSON.stringify([...user.roles].sort());
    const res = await this.db
      .prepare(
        `INSERT INTO users (
           user_id, email, display_name, password_hash,
           roles_json, status, email_verified, created_at, updated_at
         )
         SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?
         WHERE NOT EXISTS (SELECT 1 FROM users)`,
      )
      .bind(
        user.user_id,
        user.email.trim().toLowerCase(),
        user.display_name,
        user.password_hash,
        rolesJson,
        user.status,
        user.email_verified ? 1 : 0,
        user.created_at,
        user.updated_at,
      )
      .run();
    return Number(res.meta?.changes ?? 0) === 1 ? user : null;
  }

  async updateUser(
    userId: string,
    displayName: string,
    roles: ReadonlySet<string>,
    status: UserStatus,
    passwordHash: string | null,
    updatedAt: string,
  ): Promise<UserRecord | null> {
    await ensureD1Migrations(this.db);
    const rolesJson = JSON.stringify([...roles].sort());
    const res = await this.db
      .prepare(
        `UPDATE users
         SET display_name = ?, roles_json = ?, status = ?, password_hash = ?, updated_at = ?
         WHERE user_id = ?`,
      )
      .bind(displayName, rolesJson, status, passwordHash, updatedAt, userId)
      .run();
    if (Number(res.meta?.changes ?? 0) !== 1) return null;
    return this.getUserById(userId);
  }

  async markEmailVerified(userId: string): Promise<boolean> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare("UPDATE users SET email_verified = 1 WHERE user_id = ?")
      .bind(userId)
      .run();
    return Number(res.meta?.changes ?? 0) === 1;
  }

  async listUsers(limit: number): Promise<UserRecord[]> {
    await ensureD1Migrations(this.db);
    const bounded = Math.max(1, Math.min(limit, 200));
    const res = await this.db
      .prepare("SELECT * FROM users ORDER BY created_at DESC LIMIT ?")
      .bind(bounded)
      .all<Record<string, unknown>>();
    return (res.results ?? []).map(rowToUser);
  }

  async createToken(token: UserTokenRecord): Promise<UserTokenRecord> {
    await ensureD1Migrations(this.db);
    await this.db
      .prepare(
        `INSERT INTO user_tokens (
           token_id, user_id, name, token_kind, token_prefix, token_hash,
           expires_at, last_used_at, revoked_at, created_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        token.token_id,
        token.user_id,
        token.name,
        token.token_kind,
        token.token_prefix,
        token.token_hash,
        token.expires_at,
        token.last_used_at,
        token.revoked_at,
        token.created_at,
      )
      .run();
    return token;
  }

  async getTokenAndUserByHash(tokenHash: string): Promise<[UserTokenRecord, UserRecord] | null> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare(
        `SELECT
           t.token_id AS t_token_id,
           t.user_id AS t_user_id,
           t.name AS t_name,
           t.token_kind AS t_token_kind,
           t.token_prefix AS t_token_prefix,
           t.token_hash AS t_token_hash,
           t.expires_at AS t_expires_at,
           t.last_used_at AS t_last_used_at,
           t.revoked_at AS t_revoked_at,
           t.created_at AS t_created_at,
           u.user_id AS u_user_id,
           u.email AS u_email,
           u.display_name AS u_display_name,
           u.password_hash AS u_password_hash,
           u.roles_json AS u_roles_json,
           u.status AS u_status,
           u.email_verified AS u_email_verified,
           u.created_at AS u_created_at,
           u.updated_at AS u_updated_at
         FROM user_tokens t
         JOIN users u ON u.user_id = t.user_id
         WHERE t.token_hash = ?`,
      )
      .bind(tokenHash)
      .first<Record<string, unknown>>();
    if (!row) return null;
    const tObj: Record<string, unknown> = {};
    const uObj: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(row)) {
      if (k.startsWith("t_")) tObj[k.slice(2)] = v;
      else if (k.startsWith("u_")) uObj[k.slice(2)] = v;
    }
    return [rowToToken(tObj), rowToUser(uObj)];
  }

  async touchTokenLastUsed(tokenId: string, usedAt: string): Promise<void> {
    await ensureD1Migrations(this.db);
    await this.db
      .prepare("UPDATE user_tokens SET last_used_at = ? WHERE token_id = ?")
      .bind(usedAt, tokenId)
      .run();
  }

  async listTokensForUser(userId: string, includeRevoked: boolean): Promise<UserTokenRecord[]> {
    await ensureD1Migrations(this.db);
    const sql = includeRevoked
      ? "SELECT * FROM user_tokens WHERE user_id = ? ORDER BY created_at DESC"
      : "SELECT * FROM user_tokens WHERE user_id = ? AND revoked_at IS NULL ORDER BY created_at DESC";
    const res = await this.db.prepare(sql).bind(userId).all<Record<string, unknown>>();
    return (res.results ?? []).map(rowToToken);
  }

  async revokeToken(
    tokenId: string,
    ownerUserId: string | null,
    revokedAt: string,
  ): Promise<boolean> {
    await ensureD1Migrations(this.db);
    const res =
      ownerUserId === null
        ? await this.db
            .prepare("UPDATE user_tokens SET revoked_at = ? WHERE token_id = ? AND revoked_at IS NULL")
            .bind(revokedAt, tokenId)
            .run()
        : await this.db
            .prepare(
              "UPDATE user_tokens SET revoked_at = ? WHERE token_id = ? AND user_id = ? AND revoked_at IS NULL",
            )
            .bind(revokedAt, tokenId, ownerUserId)
            .run();
    return Number(res.meta?.changes ?? 0) === 1;
  }

  async revokeTokensForUser(
    userId: string,
    tokenKind: TokenKind | null,
    revokedAt: string,
  ): Promise<number> {
    await ensureD1Migrations(this.db);
    const res =
      tokenKind === null
        ? await this.db
            .prepare("UPDATE user_tokens SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL")
            .bind(revokedAt, userId)
            .run()
        : await this.db
            .prepare(
              "UPDATE user_tokens SET revoked_at = ? WHERE user_id = ? AND token_kind = ? AND revoked_at IS NULL",
            )
            .bind(revokedAt, userId, tokenKind)
            .run();
    return Number(res.meta?.changes ?? 0);
  }

  async purgeExpiredTokens(nowIso: string): Promise<number> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare(
        `DELETE FROM user_tokens
         WHERE (expires_at IS NOT NULL AND expires_at <= ?)
            OR (revoked_at IS NOT NULL AND revoked_at <= ?)`,
      )
      .bind(nowIso, nowIso)
      .run();
    return Number(res.meta?.changes ?? 0);
  }

  async createOAuthClient(client: OAuthClientRecord): Promise<OAuthClientRecord> {
    await ensureD1Migrations(this.db);
    await this.db
      .prepare(
        `INSERT INTO oauth_clients (
           client_id, owner_user_id, client_name,
           client_secret_prefix, client_secret_hash, redirect_uris_text,
           revoked_at, created_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        client.client_id,
        client.owner_user_id,
        client.client_name,
        client.client_secret_prefix,
        client.client_secret_hash,
        client.redirect_uris_text,
        client.revoked_at,
        client.created_at,
      )
      .run();
    return client;
  }

  async getOAuthClient(clientId: string): Promise<OAuthClientRecord | null> {
    await ensureD1Migrations(this.db);
    const row = await this.db
      .prepare("SELECT * FROM oauth_clients WHERE client_id = ?")
      .bind(clientId)
      .first<Record<string, unknown>>();
    return row ? rowToOAuthClient(row) : null;
  }

  async listOAuthClientsForUser(
    ownerUserId: string,
    includeRevoked: boolean,
  ): Promise<OAuthClientRecord[]> {
    await ensureD1Migrations(this.db);
    const sql = includeRevoked
      ? "SELECT * FROM oauth_clients WHERE owner_user_id = ? ORDER BY created_at DESC"
      : "SELECT * FROM oauth_clients WHERE owner_user_id = ? AND revoked_at IS NULL ORDER BY created_at DESC";
    const res = await this.db.prepare(sql).bind(ownerUserId).all<Record<string, unknown>>();
    return (res.results ?? []).map(rowToOAuthClient);
  }

  async revokeOAuthClient(
    clientId: string,
    ownerUserId: string | null,
    revokedAt: string,
  ): Promise<boolean> {
    await ensureD1Migrations(this.db);
    const res =
      ownerUserId === null
        ? await this.db
            .prepare(
              "UPDATE oauth_clients SET revoked_at = ? WHERE client_id = ? AND revoked_at IS NULL",
            )
            .bind(revokedAt, clientId)
            .run()
        : await this.db
            .prepare(
              "UPDATE oauth_clients SET revoked_at = ? WHERE client_id = ? AND owner_user_id = ? AND revoked_at IS NULL",
            )
            .bind(revokedAt, clientId, ownerUserId)
            .run();
    return Number(res.meta?.changes ?? 0) === 1;
  }

  async createOAuthCode(code: OAuthCodeRecord): Promise<OAuthCodeRecord> {
    await ensureD1Migrations(this.db);
    await this.db
      .prepare(
        `INSERT INTO oauth_codes (
           code_hash, client_id, user_id, redirect_uri, scope,
           code_challenge, code_challenge_method, expires_at, used_at, created_at
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(
        code.code_hash,
        code.client_id,
        code.user_id,
        code.redirect_uri,
        code.scope,
        code.code_challenge,
        code.code_challenge_method,
        code.expires_at,
        code.used_at,
        code.created_at,
      )
      .run();
    return code;
  }

  async consumeOAuthCode(codeHash: string, nowIso: string): Promise<OAuthCodeRecord | null> {
    await ensureD1Migrations(this.db);
    const res = await this.db
      .prepare(
        `UPDATE oauth_codes
         SET used_at = ?
         WHERE code_hash = ? AND used_at IS NULL AND expires_at > ?`,
      )
      .bind(nowIso, codeHash, nowIso)
      .run();
    if (Number(res.meta?.changes ?? 0) !== 1) return null;
    const row = await this.db
      .prepare("SELECT * FROM oauth_codes WHERE code_hash = ?")
      .bind(codeHash)
      .first<Record<string, unknown>>();
    return row ? rowToOAuthCode(row) : null;
  }
}
